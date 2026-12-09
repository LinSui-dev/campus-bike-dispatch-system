from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import threading
import pytest
from app.engine.errors import DomainError
from app.engine.events_v2 import OpenNetworkAdapter
from app.services.runtime_v2 import V2RunService
from .support import config,QueryDouble,DispatchDouble,pair,stop


@pytest.fixture
def service(client):
    def query_factory(c):
        return QueryDouble({s['id']:s for s in c['stations']})
    svc=V2RunService(client.app.state.store,query_factory,DispatchDouble)
    yield svc
    svc.close()


def start(s,request_id='start',**options):
    c=config(duration=1)
    opts={'load_sec_per_bike':1,'unload_sec_per_bike':1} | options
    return s.start(request_id,c,options=opts)


def test_pause_speed_resume_keep_position_and_seq_but_not_frozen_params(service):
    state=start(service)
    run=state['run_id']
    service.routes(run,'route',[pair('r')])
    for _ in range(6):
        service.advance()
    before=service.state(run)
    assert before['fleet']['vehicles'][0]['position']==pytest.approx([40,0])
    paused=service.control(run,{'action':'pause'})
    assert paused['seq']>before['seq'] and paused['status']=='paused'
    for _ in range(5):
        service.advance()
    assert service.state(run)==paused
    changed=service.control(run,{'action':'speed','value':600})
    assert changed['fleet']['vehicles'][0]['position']==paused['fleet']['vehicles'][0]['position']
    assert changed['context']['current_speed']==600 and changed['context']['params']['speed']==60
    service.control(run,{'action':'resume'})
    service.advance()
    assert service.state(run)['sim_time_sec']==7


@pytest.mark.parametrize('save',[False,True])
def test_reset_preserves_loaded_snapshot_when_saved_or_discards_without_fake_unload(service,save):
    run=start(service)['run_id']
    service.routes(run,'route',[pair('r')])
    for _ in range(4):
        service.advance()
    loaded=service.state(run)
    assert loaded['vehicles']['transporting']==2
    response=service.control(run,{'action':'reset','save':save})
    assert response=={'mode':'idle','saved':save,'run_id':run}
    assert service.control(run,{'action':'reset','save':save})==response
    assert service.runtime()['mode']=='idle'
    with pytest.raises(DomainError) as e:
        service.control(run,{'action':'reset','save':not save})
    assert e.value.code=='IDEMPOTENCY_CONFLICT'
    if save:
        history=service.history(run)
        assert history['states_json'][-1]['vehicles']['transporting']==2
        assert history['states_json'][-1]['fleet']['vehicles'][0]['cargo']==2
        assert history['status']=='stopped'
    else:
        with pytest.raises(DomainError) as e:
            service.history(run)
        assert e.value.status==404


def test_result_transaction_rolls_back_and_slot_is_held_until_retry(service,monkeypatch):
    run=start(service)['run_id']
    def fail(db,e):
        raise RuntimeError('INJECTED after parent write before commit')
    monkeypatch.setattr(service,'_after_write',fail)
    with pytest.raises(DomainError) as e:
        service.control(run,{'action':'stop'})
    assert e.value.code=='SAVE_FAILED'
    with pytest.raises(DomainError):
        service.history(run)
    with pytest.raises(DomainError) as e:
        start(service,'blocked')
    assert e.value.code=='BUSY' and service.runtime()['mode']=='interactive'
    monkeypatch.setattr(service,'_after_write',lambda *args:None)
    stopped=service.control(run,{'action':'stop'})
    assert stopped['status']=='stopped' and service.runtime()['mode']=='idle'
    assert service.control(run,{'action':'stop'})==stopped
    assert len([c for c in service.history(run)['commands_json'] if c['action']=='stop'])==1


def test_save_failure_can_be_discarded_and_new_run_uses_initial_configuration(service,monkeypatch):
    run=start(service)['run_id']
    monkeypatch.setattr(service,'_write_result',lambda e:(_ for _ in ()).throw(RuntimeError('INJECTED')))
    with pytest.raises(DomainError):
        service.control(run,{'action':'stop'})
    assert service.control(run,{'action':'reset','save':False})['saved'] is False
    state=start(service,'new')
    assert state['vehicles']['total']==20 and state['sim_time_sec']==0


def test_two_concurrent_creates_single_slot_and_idempotency(service):
    barrier=threading.Barrier(2)
    def call(key):
        barrier.wait()
        try:
            return key,start(service,key)
        except DomainError as e:
            return key,e
    with ThreadPoolExecutor(2) as pool:
        values=list(pool.map(call,['one','two']))
    successes=[(k,v) for k,v in values if isinstance(v,dict)]
    errors=[v for _,v in values if isinstance(v,DomainError)]
    assert len(successes)==1 and len(errors)==1 and errors[0].code=='BUSY'
    key,state=successes[0]
    assert start(service,key)==state
    with pytest.raises(DomainError) as e:
        start(service,key,check_interval_sec=60)
    assert e.value.code=='IDEMPOTENCY_CONFLICT'
    assert service.runtime()['run_id']==state['run_id']


def test_terminal_result_does_not_move_or_assign_queued_routes_and_survives_restart(service):
    c=config(duration=1)
    c['params']['dispatch_speed_kmh']=0.1
    state=service.start('terminal',c,options={'load_sec_per_bike':1,'unload_sec_per_bike':1})
    run=state['run_id']
    service.routes(run,'routes',[pair('first'),pair('second'),pair('third')])
    for _ in range(60):
        service.advance()
    final=service.state(run)
    assert final['status']=='completed' and final['vehicles']['transporting']==4
    assert final['fleet']['queue']==['third']
    assert service.runtime()['mode']=='idle'
    service.advance()
    assert service.state(run)==final
    reopened=V2RunService(service.store,service.query_factory,DispatchDouble)
    try:
        assert reopened.runtime()['mode']=='idle'
        history=reopened.history(run)
        assert history['states_json'][-1]==final
        assert history['options_json']['load_sec_per_bike']==1
    finally:
        reopened.close()


def test_runtime_replan_is_locked_published_and_saved(service):
    run=start(service)['run_id']
    service.routes(run,'route',[{'id':'multi','stops':[
        stop('s1','pickup',4),stop('s2','dropoff',1),stop('s3','pickup',2),stop('s4','dropoff',5)]}])
    for _ in range(6):
        service.advance()
    before=service.state(run)
    v=before['fleet']['vehicles'][0]
    revision=v['revision']
    result=service.replan(run,'replan',v['id'],[stop('s3','dropoff',3)],revision)
    changed=service.state(run)
    assert changed['seq']>before['seq']
    seq=changed['seq']
    assert service.replan(run,'replan',v['id'],[stop('s3','dropoff',3)],revision)==result
    assert service.state(run)['seq']==seq
    service.control(run,{'action':'stop'})
    saved=service.history(run)
    assert saved['states_json'][-1]['fleet']['vehicles'][0]['revision']==revision+1
    assert len([c for c in saved['commands_json'] if c['action']=='replan'])==1


def test_missing_v2_planner_is_explicit_not_implemented_no_fake_result(service):
    c=config(duration=1,algorithm='greedy')
    with pytest.raises(DomainError) as e:
        service.start('unready',c,options={'auto_dispatch':True,'check_interval_sec':15})
    assert e.value.status==501 and e.value.code=='NOT_IMPLEMENTED'
    assert service.runtime()['mode']=='idle'


def test_config_merge_creation_uses_the_same_v2_lock_and_idle_guard(service):
    preview=service.scenarios.preview(['morning'],420,120)
    run=start(service)['run_id']
    with pytest.raises(DomainError) as e:
        service.scenarios.create(identifier='busy-v2',name='busy',source_ids=['morning'],
            start_minute=420,duration_min=120,source_fingerprint=preview['source_fingerprint'])
    assert e.value.code=='BUSY'
    service.control(run,{'action':'reset','save':False})
    result=service.scenarios.create(identifier='ready-v2',name='ready',source_ids=['morning'],
        start_minute=420,duration_min=120,source_fingerprint=preview['source_fingerprint'])
    assert result['id']=='ready-v2'


def test_real_single_run_callback_saves_before_return(service):
    c=config(duration=1)
    result=service.run_once('callback',c)
    assert result['summary']['request_count']==0
    assert service.history(result['run_id'])['status']=='completed'
    assert service.history(result['run_id'])['config_json']['versions']['engine']=='a-v2-internal-1'


def test_exception_does_not_save_incomplete_run_and_can_discard(service,monkeypatch):
    run=start(service)['run_id']
    def fail():
        raise RuntimeError('INJECTED engine failure')
    monkeypatch.setattr(service.engines[run],'step',fail)
    service.advance()
    assert service.state(run)['status']=='aborted' and service.runtime()['mode']=='idle'
    with pytest.raises(DomainError):
        service.history(run)
    with pytest.raises(DomainError) as e:
        service.control(run,{'action':'stop'})
    assert e.value.code=='INVALID_STATE'
    assert service.control(run,{'action':'reset','save':False})['saved'] is False


def test_shutdown_does_not_persist_running_partial_experiment(service):
    run=start(service)['run_id']
    service.close()
    reopened=V2RunService(service.store,service.query_factory,DispatchDouble)
    try:
        assert reopened.runtime()['mode']=='idle'
        with pytest.raises(DomainError):
            reopened.history(run)
    finally:
        reopened.close()


def test_optional_background_owner_advances_and_saves_without_external_engine_mutation(client):
    import time
    def query_factory(c):
        return QueryDouble({s['id']:s for s in c['stations']})
    service=V2RunService(client.app.state.store,query_factory,DispatchDouble,auto_advance=True)
    try:
        c=config(duration=1)
        c['params']['speed']=600
        run=service.start('worker',c)['run_id']
        deadline=time.monotonic()+6
        while service.runtime()['mode']!='idle' and time.monotonic()<deadline:
            time.sleep(0.02)
        assert service.state(run)['status']=='completed'
        assert service.history(run)['status']=='completed'
    finally:
        service.close()
