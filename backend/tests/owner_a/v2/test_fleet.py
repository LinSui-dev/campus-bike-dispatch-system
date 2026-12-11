from copy import deepcopy
import pytest
from app.engine.errors import DomainError
from app.engine.fleet_v2 import position_on
from .support import executor,pair,stop


def total(f,stations):
    return sum(s['stock'] for s in stations.values())+sum(v['cargo'] for v in f.vehicles.values())


def test_two_busy_third_queued_then_finite_release_no_early_inventory_deduction():
    f,s=executor()
    initial=total(f,s)
    receipt=f.submit('q',[pair('r1'),pair('r2'),pair('r3')])
    assert f.submit('q',[pair('r1'),pair('r2'),pair('r3')])==receipt
    assert len(f.queue)==1 and all(v['status']=='loading' for v in f.vehicles.values())
    assert s['s1']['stock']==10 and all(v['cargo']==0 for v in f.vehicles.values())
    f.advance(2)
    assert s['s1']['stock']==6 and sum(v['cargo'] for v in f.vehicles.values())==4
    assert total(f,s)==initial
    f.advance(60)
    assert not f.queue and all(v['status']=='idle' for v in f.vehicles.values())
    assert s['s1']['stock']==4 and s['s2']['stock']==6 and total(f,s)==initial
    assert f.metrics['queue_wait_sec']==14
    assert f.metrics['bike_m']==pytest.approx(600)
    assert f.metrics['empty_distance_m']==pytest.approx(100)


def test_multi_stop_load_continues_between_stations_and_actual_metrics():
    f,s=executor(capacity=6,count=1)
    stops=[stop('s1','pickup',4),stop('s2','dropoff',1),stop('s3','pickup',2),stop('s4','dropoff',5)]
    f.submit('multi',[{'id':'multi','stops':stops}])
    initial=total(f,s)
    f.advance(4)
    assert f.vehicles['v1']['cargo']==4
    f.advance(15)
    assert f.vehicles['v1']['cargo']==3 and s['s2']['stock']==1
    f.advance(27)
    assert f.vehicles['v1']['cargo']==5
    f.advance(42)
    assert f.vehicles['v1']['cargo']==0 and f.vehicles['v1']['status']=='idle'
    assert [p['actual_quantity'] for p in f.routes['multi']['stops']]==[4,1,2,5]
    assert f.metrics['bike_m']==pytest.approx(1200) and total(f,s)==initial


def test_partial_pickup_rechecks_stock_at_completion_and_does_not_create_bikes():
    f,s=executor(count=1)
    f.submit('partial',[pair('p',4)])
    s['s1']['stock']=1  # Isolated executor: an external borrow removed 9 before loading completed.
    initial=total(f,s)
    f.advance(30)
    assert [x['actual_quantity'] for x in f.routes['p']['stops']]==[1,1]
    assert total(f,s)==initial and s['s2']['stock']==1
    assert f.metrics['bike_m']==pytest.approx(100)


def test_no_pickup_available_finishes_with_zero_and_no_negative_cargo():
    f,s=executor(count=1)
    f.submit('empty',[pair('p',4)])
    s['s1']['stock']=0
    initial=total(f,s)
    f.advance(30)
    assert f.metrics['picked_quantity']==0 and f.metrics['delivered_quantity']==0
    assert f.routes['p']['status']=='completed' and total(f,s)==initial


def test_full_unload_keeps_cargo_partial_delivery_and_recovery():
    f,s=executor(count=1)
    f.submit('blocked',[pair('p',4)])
    f.advance(4)
    s['s2']['stock']=19  # External returns after acceptance; earlier planning claims do not reserve physical space.
    initial=total(f,s)
    f.advance(18)
    v=f.vehicles['v1']
    assert v['status']=='blocked'  # One bike fitted at t15; the other three must remain loaded.
    assert v['cargo']==3 and s['s2']['stock']==20
    # Above retry must actually remain blocked while no space exists.
    assert total(f,s)==initial
    s['s2']['stock']-=3  # External borrowers free slots; keep the removed vehicles outside this isolated executor.
    initial-=3
    f.advance(20)
    f.advance(23)
    assert v['status']=='idle' and v['cargo']==0
    assert s['s2']['stock']==20 and total(f,s)==initial
    assert f.routes['p']['stops'][1]['actual_quantity']==4


def test_replan_preserves_current_leg_and_completed_stops_replaces_only_tail():
    f,s=executor(count=1)
    original=[stop('s1','pickup',4),stop('s2','dropoff',1),stop('s3','pickup',2),stop('s4','dropoff',5)]
    f.submit('r',[{'id':'r','stops':original}])
    f.advance(6)
    v=f.vehicles['v1']
    leg=deepcopy(v['leg'])
    locked=deepcopy(f.routes['r']['stops'][1])
    result=f.replan('rp','v1',[stop('s3','dropoff',3)],v['revision'])
    assert v['leg']==leg and f.routes['r']['stops'][1]==locked
    assert len(f.routes['r']['stops'])==3
    assert f.replan('rp','v1',[stop('s3','dropoff',3)],result['revision']-1)==result
    f.advance(40)
    assert s['s2']['stock']==1 and s['s3']['stock']==13 and s['s4']['stock']==0
    assert v['status']=='idle' and v['cargo']==0


@pytest.mark.parametrize('tail,revision,code',[
    ([],0,'STALE_ROUTE'),
    ([],1,'UNDROPPED_CARGO'),
    ([stop('s2','dropoff',11)],1,'INVALID_FLEET_PLAN'),
])
def test_invalid_replan_is_atomic(tail,revision,code):
    f,s=executor(count=1)
    f.submit('r',[pair('r',4)])
    before=f.snapshot()
    with pytest.raises(DomainError) as e:
        f.replan('bad','v1',tail,revision)
    assert e.value.code==code
    assert f.snapshot()==before


@pytest.mark.parametrize('plans,code',[
    ([pair('one',6),pair('two',6)],'STALE_FLEET_PLAN'),
    ([pair('same'),pair('same')],'INVALID_FLEET_PLAN'),
    ([{'id':'over','stops':[stop('s1','pickup',11),stop('s2','dropoff',11)]}],'INVALID_FLEET_PLAN'),
    ([{'id':'negative','stops':[stop('s2','dropoff',1)]}],'INVALID_FLEET_PLAN'),
    ([{'id':'left','stops':[stop('s1','pickup',1)]}],'UNDROPPED_CARGO'),
])
def test_atomic_acceptance_no_duplicate_promises(plans,code):
    f,s=executor()
    before=f.snapshot(),deepcopy(s)
    with pytest.raises(DomainError) as e:
        f.submit('bad',plans)
    assert e.value.code==code and (f.snapshot(),s)==before


def test_positions_follow_polyline_and_do_not_mutate_snapshot():
    f,s=executor(count=1)
    f.submit('r',[pair('r',4)])
    f.advance(9)
    state=f.snapshot()
    assert state['vehicles'][0]['position']==pytest.approx([50,0])
    state['vehicles'][0]['cargo']=999
    assert f.vehicles['v1']['cargo']==4
    assert position_on([[0,0],[0,10],[10,10]],0.75)==[5,10]


def test_horizon_does_not_assign_waiting_routes():
    f,s=executor(count=1)
    f.end_sec=14
    f.submit('q',[pair('one'),pair('two')])
    f.advance(14)
    assert f.routes['one']['status']=='completed'
    assert f.routes['two']['status']=='queued' and f.metrics['completed_routes']==1


def test_two_vehicles_recheck_same_last_slot_at_unload_completion():
    f,s=executor()
    f.submit('two',[pair('first',4),pair('second',4)])
    f.advance(4)
    s['s2']['stock']=19
    initial=total(f,s)
    f.advance(20)
    assert all(v['status']=='blocked' for v in f.vehicles.values())
    assert sorted(v['cargo'] for v in f.vehicles.values())==[3,4]
    assert s['s2']['stock']==20 and f.metrics['delivered_quantity']==1
    assert total(f,s)==initial
    f.advance(30)
    assert f.metrics['delivered_quantity']==1 and total(f,s)==initial


def test_route_port_failure_does_not_leave_partial_accepted_routes():
    f,s=executor()
    before=f.snapshot(),deepcopy(s)
    def fail(*args,**kwargs):
        raise NotImplementedError('TEST ONLY missing route port')
    f.network.route=fail
    with pytest.raises(NotImplementedError):
        f.submit('port',[pair('first',2,source='s3',destination='s4')])
    assert (f.snapshot(),s)==before


@pytest.mark.parametrize('quantity',[0,-1,True,1.5])
def test_route_quantity_must_be_positive_integer(quantity):
    f,s=executor()
    before=f.snapshot(),deepcopy(s)
    with pytest.raises(DomainError) as e:
        f.submit('bad',[pair('bad',quantity)])
    assert e.value.code=='INVALID_FLEET_PLAN'
    assert (f.snapshot(),s)==before


def test_two_routes_do_not_promise_same_last_destination_slots():
    f,s=executor(stocks=(10,18,10,0))
    before=f.snapshot(),deepcopy(s)
    with pytest.raises(DomainError) as e:
        f.submit('capacity',[pair('one',2),pair('two',2)])
    assert e.value.code=='STALE_FLEET_PLAN' and (f.snapshot(),s)==before


def test_predicted_eta_is_retained_but_actual_arrival_uses_queue_and_physics():
    f,s=executor(count=1)
    first=pair('first')
    queued=pair('queued')
    queued['stops'][0]['estimated_arrival_sec']=10
    queued['stops'][1]['estimated_arrival_sec']=20
    f.submit('plans',[first,queued])
    f.advance(40)
    pickup,drop=f.routes['queued']['stops']
    assert pickup['arrival_sec']==24 and pickup['arrival_delay_sec']==14
    assert drop['arrival_sec']==36 and drop['arrival_delay_sec']==16
    assert pickup['estimated_arrival_sec']==10 and drop['estimated_arrival_sec']==20


def test_two_vehicles_execute_multi_stop_routes_concurrently_without_shared_inventory_overpromise():
    f,s=executor(stocks=(12,0,12,0),capacity=8,count=2)
    a={'id':'a','vehicle_id':'v1','stops':[stop('s1','pickup',4),stop('s2','dropoff',2),
                                       stop('s3','pickup',2),stop('s4','dropoff',4)]}
    b={'id':'b','vehicle_id':'v2','stops':[stop('s3','pickup',4),stop('s4','dropoff',2),
                                       stop('s1','pickup',2),stop('s2','dropoff',4)]}
    initial=total(f,s)
    f.submit('multi-two',[a,b])
    f.advance(25)
    assert all(v['status']=='loaded_travel' for v in f.vehicles.values())
    assert sorted(v['cargo'] for v in f.vehicles.values())==[2,4]
    f.advance(120)
    assert all(v['cargo']==0 and v['status']=='idle' for v in f.vehicles.values())
    assert [s[k]['stock'] for k in ('s1','s2','s3','s4')]==[6,6,6,6]
    assert total(f,s)==initial and f.metrics['bike_m']==pytest.approx(2400)


def test_replan_during_loading_keeps_current_service_and_delivers_future_cargo():
    f,s=executor(count=1)
    f.submit('route',[pair('r',4)])
    v=f.vehicles['v1']
    due=v['due_sec']
    locked=deepcopy(f.routes['r']['stops'][0])
    f.replan('rp','v1',[stop('s3','dropoff',4)],v['revision'])
    assert v['due_sec']==due and v['status']=='loading'
    assert f.routes['r']['stops'][0]==locked and v['cargo']==0
    f.advance(30)
    assert s['s1']['stock']==6 and s['s2']['stock']==0 and s['s3']['stock']==14
    assert v['cargo']==0 and v['status']=='idle'


def test_staged_pickup_waits_at_station_then_loads_arrived_bikes():
    """候车装车：not_before_sec 之前到站只等候；取车量可以超过派单时的库存（取届时停进来的车）。"""
    f,s=executor(stocks=(10,0,3,0),capacity=10,count=1)
    plan={'id':'stage','stops':[{'station_id':'s3','action':'pickup','quantity':8,'not_before_sec':100},
                                stop('s4','dropoff',8)]}
    f.submit('stage',[plan])
    f.advance(40)
    v=f.vehicles['v1']
    assert v['status']=='staged' and v['station_id']=='s3' and v['due_sec']==100
    assert f.snapshot()['planning_claims']['staged_pickup']=={'s3':8}
    assert f.snapshot()['planning_claims']['pickup']=={}
    s['s3']['stock']=12            # 上课前的到站高峰：车陆续停进来
    f.advance(99)
    assert v['status']=='staged' and v['cargo']==0
    f.advance(200)
    route=f.routes['stage']
    assert route['stops'][0]['actual_quantity']==8 and s['s3']['stock']==4
    assert route['status']=='completed' and s['s4']['stock']==8


def test_staged_pickup_field_validated():
    f,_=executor()
    with pytest.raises(DomainError):
        f.submit('bad',[{'id':'bad','stops':[stop('s1','pickup',2),
                                             {'station_id':'s2','action':'dropoff','quantity':2,'not_before_sec':5}]}])
    with pytest.raises(DomainError):
        f.submit('bad2',[{'id':'bad2','stops':[{'station_id':'s1','action':'pickup','quantity':30,'not_before_sec':5},
                                               stop('s2','dropoff',30)]}])
