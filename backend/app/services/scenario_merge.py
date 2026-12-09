"""A-internal v2 scene composition. Wire DTOs/URIs remain subject to E's contract freeze."""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json

from app.engine.errors import DomainError
from .validation import validate, scenario_rules


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                             ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()


def effective_rate(od, minute):
    multiplier = next((p['multiplier'] for p in od['periods']
                       if p['start_min'] <= minute < p['end_min']), 1)
    return Decimal(str(od['rate_per_min'])) * Decimal(str(multiplier))


def compose_scenarios(sources, start_minute, duration_min):
    if (type(start_minute) is not int or not 0 <= start_minute < 1440
            or type(duration_min) is not int or not 1 <= duration_min <= 1440):
        raise DomainError('INVALID_TIME_RANGE', '目标起点须为当天分钟，时长为1至1440分钟')
    if not isinstance(sources, list) or not sources:
        raise DomainError('INVALID_SOURCES', '至少选择一个来源场景')
    if len({s['id'] for s in sources}) != len(sources):
        raise DomainError('DUPLICATE_SOURCE', '来源场景不能重复')
    end = start_minute + duration_min
    windows, cuts, pairs = [], {start_minute, end}, set()
    for s in sorted(deepcopy(sources), key=lambda s: s['id']):
        validate('Scenario', s)
        # Content rules also apply when this pure function is used without a Store.
        station_ids = {o[k]: {'active': True} for o in s['od_demands'] for k in ('origin_id','destination_id')}
        scenario_rules(s, station_ids)
        candidates = [s['start_minute'] + offset for offset in (-1440, 0, 1440)]
        aligned = [t for t in candidates if start_minute <= t and t+s['duration_min'] <= end]
        if len(aligned) != 1:
            raise DomainError('OUT_OF_RANGE', '来源完整时间窗必须落在目标轴内', {'source_id': s['id']})
        t = aligned[0]
        mapping = {(o['origin_id'],o['destination_id']): o for o in s['od_demands']}
        windows.append((s, t, mapping))
        cuts.update((t,t+s['duration_min']))
        for pair, od in mapping.items():
            pairs.add(pair)
            for p in od['periods']:
                cuts.update((t+p['start_min'],t+p['end_min']))
    cuts = sorted(cuts)
    demands, overlaps, expected = [], [], Decimal(0)
    for pair in sorted(pairs):
        segments = []
        for a,b in zip(cuts,cuts[1:]):
            contributors = [(s['id'], effective_rate(mapping[pair], a-t))
                for s,t,mapping in windows if pair in mapping and t <= a < t+s['duration_min']]
            rate = sum((r for _,r in contributors), Decimal(0))
            expected += rate * Decimal(str(b-a))
            if segments and segments[-1][2] == rate:
                segments[-1] = (segments[-1][0], b, rate)
            else:
                segments.append((a,b,rate))
            positive = sorted(s for s,r in contributors if r>0)
            if len(positive)>1:
                warning={'origin_id':pair[0],'destination_id':pair[1],'start_min':a-start_minute,
                         'end_min':b-start_minute,'source_ids':positive,'effective_rate_per_min':float(rate)}
                if (overlaps and all(overlaps[-1][k]==warning[k] for k in
                    ('origin_id','destination_id','source_ids','effective_rate_per_min'))
                    and overlaps[-1]['end_min']==warning['start_min']):
                    overlaps[-1]['end_min']=warning['end_min']
                else:
                    overlaps.append(warning)
        # Base 1 request/min; an exhaustive period list explicitly encodes every zero-demand gap.
        demands.append({'origin_id':pair[0],'destination_id':pair[1],'rate_per_min':1,
                        'periods':[{'start_min':a-start_minute,'end_min':b-start_minute,
                                    'multiplier':float(rate)} for a,b,rate in segments]})
    content={'sources': sorted(deepcopy(sources),key=lambda s:s['id']),
             'start_minute':start_minute,'duration_min':duration_min}
    return {'draft_schema':'a-v2-internal-1','source_fingerprint':fingerprint(content),
            'source_ids':[s['id'] for s in content['sources']], 'start_minute':start_minute,
            'duration_min':duration_min,'od_demands':demands,'overlaps':overlaps,
            'expected_requests':float(expected)}


class ScenarioMergeService:
    def __init__(self, owner):
        """owner is the existing RunManager; use its single lock and idle guard."""
        self.owner = owner

    def preview(self, source_ids, start_minute, duration_min):
        with self.owner.lock:
            if not isinstance(source_ids,list) or not source_ids or any(not isinstance(s,str) for s in source_ids):
                raise DomainError('INVALID_SOURCES', '来源ID必须为非空字符串列表')
            sources=[self.owner.store.scenario(s) for s in source_ids]
            for s in sources:
                scenario_rules(s,self.owner.store.station_map())
            return compose_scenarios(sources,start_minute,duration_min)

    def create(self, *, identifier, name, source_ids, start_minute, duration_min, source_fingerprint):
        with self.owner.lock:
            self.owner.idle()
            preview=self.preview(source_ids,start_minute,duration_min)
            if source_fingerprint != preview['source_fingerprint']:
                raise DomainError('SOURCE_CHANGED','来源或目标时间已变化，请重新预览确认',status=409)
            scenario={'id':identifier,'name':name,'start_minute':start_minute,'duration_min':duration_min,
                      'description':'合并副本；来源：'+', '.join(preview['source_ids']),
                      'is_preset':False,'od_demands':deepcopy(preview['od_demands'])}
            return self.owner.store.create_scenario(scenario)
