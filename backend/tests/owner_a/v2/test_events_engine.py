from copy import deepcopy
import pytest
from contracts.python_interfaces import NetworkError
from app.engine.errors import DomainError
from app.engine.events_v2 import EventTimeline,NetworkView,OpenNetworkAdapter
from app.services.scenario_merge import effective_rate
from .support import config,engine,event,pair,QueryDouble,FixedNetwork


def adjustment(multiplier=1,add=0):
    return {'origin_id':'s1','destination_id':'s2','multiplier':multiplier,'add_rate_per_min':add}


def timeline(events):
    return EventTimeline(events,600,{'s1','s2','s3','s4'},{'e1','e2','e3'})


def test_event_half_open_boundaries_preannounced_and_surprise_visibility():
    t=timeline([event('known',announced=0),event('surprise',kind='exam_week')])
    assert [e['id'] for e in t.visible(0)]==['known']
    assert t.visible(0)[0]['status']=='announced'
    assert [e['status'] for e in t.visible(60)]==['active','active']
    assert [e['status'] for e in t.visible(120)]==['ended','ended']
    assert t.visible(0)[0]['end_sec']==120


def test_multipliers_compose_on_base_rates_additions_are_not_multiplied():
    t=timeline([event('a',announced=0,adjustments=[adjustment(2,4)]),
                event('b',kind='exam_week',announced=0,adjustments=[adjustment(3,5)])])
    c=config()
    c['scenario']['od_demands']=[{'origin_id':'s1','destination_id':'s2','rate_per_min':2,'periods':[]}]
    result=t.scenario(c['scenario'],600)
    od=result['od_demands'][0]
    assert [float(effective_rate(od,m)) for m in (0,0.99,1,1.99,2,9)]==[2,2,21,21,2,2]


def test_hidden_future_demand_never_crosses_predictor_boundary():
    hidden=event('secret-activity',start=60,end=120,adjustments=[adjustment(1,30)])
    a=engine(options={'events':[hidden]})
    b=engine()
    a.step(); b.step()
    av,bv=a.planner_input(),b.planner_input()
    assert av['state']==bv['state']
    assert av['scenario']==bv['scenario']
    assert av['state']['events']==[]
    assert a.requests!=b.requests  # The realization exists privately inside A only.
    assert 'requests' not in av and 'config' not in av
    announced=engine(options={'events':[hidden | {'announced_sec':0}]})
    announced.step()
    assert announced.planner_input()['scenario']!=bv['scenario']


def test_future_road_query_sees_only_announced_closures_and_restores():
    c=config()
    query=QueryDouble({s['id']:s for s in c['stations']})
    t=timeline([event('road','road_closure',start=60,end=120,edges=['e1'])])
    view=NetworkView(query,t,lambda:0,known_at=0)
    assert view.route('s1','s2',at_sec=90)['distance_m']==100
    active=NetworkView(query,t,lambda:60,known_at=60)
    assert active.route('s1','s2',at_sec=90)['distance_m']==300
    assert active.route('s1','s2',at_sec=120)['distance_m']==100
    with pytest.raises(DomainError):
        active.route('s1','s2',at_sec=59)
    announced=timeline([event('road','road_closure',start=60,end=120,announced=0,edges=['e1'])])
    known=NetworkView(query,announced,lambda:0,known_at=0)
    assert known.route('s1','s2',at_sec=90)['distance_m']==300


def test_v1_open_adapter_refuses_to_ignore_closed_edges():
    c=config()
    query=QueryDouble({s['id']:s for s in c['stations']})
    adapter=OpenNetworkAdapter(FixedNetwork(query))
    assert adapter('s1','s2',closed_edge_ids=frozenset())['distance_m']==100
    with pytest.raises(NotImplementedError):
        adapter('s1','s2',closed_edge_ids=frozenset({'e1'}))


@pytest.mark.parametrize('change',[
    {'start_sec':120,'end_sec':60}, {'announced_sec':61}, {'closed_edge_ids':['missing']},
    {'kind':'other'}, {'end_sec':601}, {'start_sec':True},
    {'demand_adjustments':[adjustment(float('inf'))]},
    {'demand_adjustments':[adjustment(),adjustment()]},
])
def test_bad_event_inputs_fail_without_implicit_clipping(change):
    with pytest.raises(DomainError) as e:
        timeline([event() | change])
    assert e.value.code=='INVALID_EVENT'


def test_current_leg_finishes_but_new_leg_obeys_current_closure():
    c=config(duration=1)
    e=engine(c,{'events':[event('road','road_closure',start=5,end=20,edges=['e1'])]})
    e.step()
    e.submit_routes('manual',[pair('trip')])
    for _ in range(5):
        e.step()
    vehicle=e.fleet.vehicles['vehicle-001']
    assert vehicle['leg']['distance_m']==100  # Accepted at t2, before surprise closure t5.
    assert e.snapshot()['fleet']['vehicles'][0]['position']==pytest.approx([30,0])
    for _ in range(9):
        e.step()
    assert vehicle['status']=='idle' and e.stations['s2']['stock']==2
    assert e.timeline.closed_edges(5)==frozenset({'e1'})
    assert e.timeline.closed_edges(20)==frozenset()


def test_disconnected_new_leg_retains_cargo_and_retries_after_road_restores():
    e=engine(config(duration=1),{'events':[event('road','road_closure',start=1,end=20,edges=['e1'])]},disconnect=True)
    e.step(); e.submit_routes('manual',[pair('trip')])
    for _ in range(10):
        e.step()
    vehicle=e.fleet.vehicles['vehicle-001']
    assert vehicle['status']=='blocked' and vehicle['cargo']==2
    assert e.stations['s1']['stock']==8 and e.snapshot()['vehicles']['transporting']==2
    for _ in range(25):
        e.step()
    assert vehicle['status']=='idle' and vehicle['cargo']==0
    assert e.stations['s2']['stock']==2 and e.fleet.metrics['blocked_vehicle_sec']==18
    e.assert_invariants()


def test_unreachable_user_request_fails_once_without_losing_bike():
    e=engine(config(duration=1),{'events':[event('road','road_closure',start=0,end=20,edges=['e1'])]},disconnect=True)
    e.requests=[{'id':'req-000000000001','time_sec':0,'executed_sec':0,'origin_id':'s1','destination_id':'s2'}]
    state=e.step()
    assert state['metrics']['request_count']==1 and state['metrics']['borrow_failed']==1
    assert state['metrics']['borrow_success']==0 and state['vehicles']['riding']==0
    assert state['station_metrics']['s1']['unreachable_requests']==1
    e.assert_invariants()


def test_automatic_clock_checks_no_duplicate_on_pause_and_no_dispatch_at_end():
    calls=[]
    def planner(view):
        calls.append(view)
        return [pair('auto-trip')] if len(calls)==1 else []
    e=engine(config(duration=1,algorithm='greedy'),{'auto_dispatch':True,'check_interval_sec':15},planner)
    e.step()
    e.status='paused'
    paused=e.snapshot()
    for _ in range(5):
        assert e.step()==paused
    e.status='running'
    while e.status=='running':
        e.step()
    assert [x['sim_time_sec'] for x in e.auto_checks]==[0,15,30,45]
    assert len(calls)==4 and e.stations['s2']['stock']==2
    assert e.snapshot()['metrics']['dispatch_quantity']==2
    assert e.snapshot()['metrics']['dispatch_cost_bike_m']==pytest.approx(200)
    assert e.step()['seq']==e.snapshot()['seq']


def test_all_day_930_minutes_conserves_and_reports_real_shortage_not_fabricated_recovery():
    c=config(duration=930)
    c['params']['step_sec']=60
    c['scenario']['duration_min']=930
    c['scenario']['od_demands']=[{'origin_id':'s1','destination_id':'s2','rate_per_min':0.1,'periods':[]}]
    e=engine(c)
    while e.status=='running':
        state=e.step()
        e.assert_invariants()
        assert state['vehicles']['total']==20
    assert state['sim_time_sec']==930*60
    assert state['metrics']['request_count']>10
    assert state['metrics']['borrow_failed']>0
    assert state['station_metrics']['s1']['shortage_sec']>0
    assert len(e.samples)==931


def test_fixed_seed_visible_state_and_business_metrics_reproduce():
    c=config(duration=2)
    c['params']['step_sec']=10
    c['scenario']['od_demands']=[{'origin_id':'s1','destination_id':'s2','rate_per_min':2,'periods':[]}]
    a,b=engine(c),engine(deepcopy(c))
    assert a.requests==b.requests
    while a.status=='running':
        a.step(); b.step()
    assert a.snapshot()==b.snapshot()


def test_predictor_network_object_contains_no_hidden_event_records():
    hidden=event('secret-road','road_closure',start=60,end=120,edges=['e1'])
    e=engine(options={'events':[hidden]})
    e.step()
    view=e.planner_input()
    assert e.timeline.events[0]['id']=='secret-road'
    assert view['network'].timeline.events==[]
    view['network'].timeline.events.append(hidden)
    assert len(e.timeline.events)==1  # The known timeline is detached from the actual scheduler.


def test_event_activation_must_align_with_request_execution_buckets():
    c=config(duration=2)
    c['params']['step_sec']=60
    with pytest.raises(DomainError) as error:
        engine(c,{'events':[event('unaligned',start=30,end=90,adjustments=[adjustment(1,30)])]})
    assert error.value.code=='INVALID_EVENT_TIME'


def test_v2_manual_routes_respect_retained_max_dispatch_parameter_atomically():
    c=config(duration=1)
    c['params']['max_dispatch']=1
    e=engine(c)
    e.step()
    before=e.snapshot()
    with pytest.raises(DomainError) as error:
        e.submit_routes('over-budget',[pair('over',2)])
    assert error.value.code=='INVALID_FLEET_PLAN'
    assert e.snapshot()==before


def test_local_shortage_then_transport_arrives_and_borrow_recovers_at_recorded_times():
    e=engine(config(duration=1))
    e.requests=[{'id':f'req-{i:012d}','time_sec':t,'executed_sec':t,'origin_id':'s2','destination_id':'s1'}
                for i,t in enumerate((1,16),start=1)]
    e.step(); e.submit_routes('supply',[pair('supply',2)])
    at={}
    while e.now<46:
        state=e.step()
        if e.now in (1,4,13,14,16,46):
            at[e.now]=state
    assert at[1]['metrics']['borrow_failed']==1 and at[1]['stations'][1]['stock']==0
    assert at[4]['vehicles']['transporting']==2 and at[13]['stations'][1]['stock']==0
    assert at[14]['stations'][1]['stock']==2
    assert at[16]['metrics']['borrow_success']==1
    assert at[16]['station_metrics']['s2']['shortage_sec']==14
    assert at[46]['metrics']['first_return_success']==1
    assert at[46]['metrics']['dispatch_cost_bike_m']==pytest.approx(200)


def test_manual_route_and_planner_commands_use_distinct_idempotency_namespaces():
    e=engine()
    e.step()
    assert e.dispatch('same')['route_ids']==[]
    result=e.submit_routes('same',[pair('manual')])
    assert result['route_ids']==['manual'] and result['request_id']=='same'
    assert e.dispatch('same')['route_ids']==[]
    assert e.submit_routes('same',[pair('manual')])==result


def test_all_day_two_vehicles_multi_stop_automatic_clock_and_three_event_kinds_conserve():
    c=config(duration=930,algorithm='greedy')
    c['params']['step_sec']=60
    c['scenario']['duration_min']=930
    c['scenario']['od_demands']=[{'origin_id':'s1','destination_id':'s2','rate_per_min':0.05,'periods':[]}]
    events=[event('arrival-activity',start=450*60,end=510*60,announced=180*60,
                  adjustments=[adjustment(1,0.05)]),
            event('exam','exam_week',start=600*60,end=720*60,announced=0,
                  adjustments=[adjustment(0.7)]),
            event('road','road_closure',start=300*60,end=330*60,edges=['e1'])]
    def fixed_initial_planner(view):
        # A-only fixed routes; not a B prediction/optimization claim.
        if view['state']['sim_time_sec']:
            return []
        return [
            {'id':'day-a','vehicle_id':'vehicle-001','stops':[
                {'station_id':'s3','action':'pickup','quantity':2},
                {'station_id':'s1','action':'dropoff','quantity':1},
                {'station_id':'s3','action':'pickup','quantity':2},
                {'station_id':'s2','action':'dropoff','quantity':3}]},
            {'id':'day-b','vehicle_id':'vehicle-002','stops':[
                {'station_id':'s1','action':'pickup','quantity':2},
                {'station_id':'s4','action':'dropoff','quantity':1},
                {'station_id':'s3','action':'pickup','quantity':1},
                {'station_id':'s2','action':'dropoff','quantity':2}]},
        ]
    e=engine(c,{'events':events,'auto_dispatch':True,'check_interval_sec':900},fixed_initial_planner)
    observed=set()
    while e.status=='running':
        state=e.step()
        e.assert_invariants()
        observed.update(x['kind'] for x in state['events'] if x['status']=='active')
        v=state['vehicles']
        assert v['total']==v['parked']+v['riding']+v['waiting']+v['transporting']==20
    assert observed=={'activity','exam_week','road_closure'}
    assert e.fleet.metrics['completed_routes']==2 and e.fleet.metrics['picked_quantity']==7
    assert len(e.auto_checks)==62 and e.auto_checks[-1]['sim_time_sec']==915*60
    assert len(e.samples)==931 and state['sim_time_sec']==930*60


def test_shortage_integrates_exact_transfer_time_between_published_boundaries():
    c=config(duration=1)
    c['params']['step_sec']=60
    e=engine(c)
    e.step(); e.submit_routes('supply',[pair('supply',2)])
    state=e.step()
    assert state['sim_time_sec']==60 and state['status']=='completed'
    assert state['fleet']['routes'][0]['stops'][1]['completed_sec']==14
    assert state['station_metrics']['s2']['shortage_sec']==14
    assert state['station_metrics']['s4']['shortage_sec']==60
    assert state['metrics']['shortage_station_min']==pytest.approx(74/60)
