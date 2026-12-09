from copy import deepcopy
import pytest
from app.engine.errors import DomainError
from app.services.scenario_merge import compose_scenarios, effective_rate, ScenarioMergeService
from .support import config


def scenario(identifier,start=480,duration=60,rate=2,periods=None,reverse=False):
    c=config()
    return c['scenario'] | {'id':identifier,'start_minute':start,'duration_min':duration,
        'od_demands':[{'origin_id':'s2' if reverse else 's1','destination_id':'s1' if reverse else 's2',
                       'rate_per_min':rate,'periods':periods or []}]}


def test_merge_adds_effective_rates_with_zero_gaps_and_base_fallback():
    a=scenario('a',480,60,2,[{'start_min':0,'end_min':15,'multiplier':3}])
    b=scenario('b',510,30,5)
    result=compose_scenarios([a,b],420,180)
    od=result['od_demands'][0]
    assert [float(effective_rate(od,t)) for t in (0,59,60,74,75,89,90,119,120,179)]==[0,0,6,6,2,2,7,7,0,0]
    assert result['expected_requests']==6*15+2*15+7*30
    assert result['overlaps']==[{'origin_id':'s1','destination_id':'s2','start_min':90,'end_min':120,
                                'source_ids':['a','b'],'effective_rate_per_min':7}]
    assert result==compose_scenarios([b,a],420,180)
    assert a['od_demands'][0]['rate_per_min']==2


def test_merge_direction_is_distinct_and_periods_do_not_overlap():
    result=compose_scenarios([scenario('a'),scenario('b',reverse=True)],480,60)
    assert len(result['od_demands'])==2 and result['overlaps']==[]
    assert all(o['periods']==[{'start_min':0,'end_min':60,'multiplier':2}] for o in result['od_demands'])


def test_merge_cross_midnight_alignment_and_duration_limit():
    result=compose_scenarios([scenario('late',1380,60),scenario('early',30,30)],1320,240)
    od=result['od_demands'][0]
    assert float(effective_rate(od,60))==2
    assert float(effective_rate(od,120))==0
    assert float(effective_rate(od,150))==2
    assert float(effective_rate(od,180))==0


@pytest.mark.parametrize('sources,start,duration,code',[
    ([],0,60,'INVALID_SOURCES'),
    ([scenario('a'),scenario('a')],480,60,'DUPLICATE_SOURCE'),
    ([scenario('a')],490,60,'OUT_OF_RANGE'),
    ([scenario('a')],420,60,'OUT_OF_RANGE'),
    ([scenario('a')],480,1441,'INVALID_TIME_RANGE'),
    ([scenario('a')],True,60,'INVALID_TIME_RANGE'),
])
def test_merge_rejects_boundaries_and_duplicates(sources,start,duration,code):
    with pytest.raises(DomainError) as e:
        compose_scenarios(sources,start,duration)
    assert e.value.code==code


def test_merge_preview_has_no_side_effect_create_is_independent_and_stale_is_rejected(client):
    owner=client.app.state.manager
    service=ScenarioMergeService(owner)
    before=owner.store.scenario('morning')
    preview=service.preview(['morning'],420,120)
    assert owner.store.scenario('morning')==before
    created=service.create(identifier='merged',name='合并',source_ids=['morning'],start_minute=420,
                           duration_min=120,source_fingerprint=preview['source_fingerprint'])
    assert created['is_preset'] is False
    owner.store.patch_scenario('morning',{'name':'changed'})
    assert owner.store.scenario('merged')==created
    with pytest.raises(DomainError) as error:
        service.create(identifier='stale',name='old',source_ids=['morning'],start_minute=420,
                       duration_min=120,source_fingerprint=preview['source_fingerprint'])
    assert error.value.code=='SOURCE_CHANGED'
    with pytest.raises(DomainError) as error:
        owner.store.scenario('stale')
    assert error.value.status==404
    owner.mode='interactive'
    with pytest.raises(DomainError) as error:
        service.create(identifier='busy',name='busy',source_ids=['morning'],start_minute=420,
                       duration_min=120,source_fingerprint=preview['source_fingerprint'])
    assert error.value.code=='BUSY'
    owner.mode='idle'
