"""Internal event clock and visibility filtering. No requests/future realizations cross this boundary."""
from copy import deepcopy
from decimal import Decimal
from math import isfinite
from app.engine.errors import DomainError
from app.services.scenario_merge import effective_rate


class EventTimeline:
    def __init__(self, events, duration_sec, station_ids, edge_ids):
        if not isinstance(events,list):
            raise DomainError('INVALID_EVENT','事件须为列表')
        self.events=deepcopy(events)
        seen=set()
        for e in self.events:
            required={'id','kind','start_sec','end_sec','announced_sec','demand_adjustments','closed_edge_ids'}
            if not isinstance(e,dict) or set(e)!=required:
                raise DomainError('INVALID_EVENT','事件字段不完整或含未知字段')
            if (not isinstance(e['id'],str) or not e['id'] or e['id'] in seen or
                e['kind'] not in ('activity','exam_week','road_closure') or
                any(type(e[k]) is not int for k in ('start_sec','end_sec')) or
                not 0<=e['start_sec']<e['end_sec']<=duration_sec):
                raise DomainError('INVALID_EVENT','事件ID、种类或半开时间窗非法')
            seen.add(e['id'])
            announced=e['announced_sec']
            if announced is not None and (type(announced) is not int or not 0<=announced<=e['start_sec']):
                raise DomainError('INVALID_EVENT','预告时间必须不晚于生效时间')
            edges=e['closed_edge_ids']
            if (not isinstance(edges,list) or any(not isinstance(x,str) for x in edges)
                    or len(set(edges))!=len(edges) or not set(edges)<=set(edge_ids)):
                raise DomainError('INVALID_EVENT','封闭边必须存在且不重复')
            if e['kind']!='road_closure' and edges:
                raise DomainError('INVALID_EVENT','只有修路事件可以封闭边')
            if not isinstance(e['demand_adjustments'],list):
                raise DomainError('INVALID_EVENT','需求调整必须为列表')
            pairs=set()
            for a in e['demand_adjustments']:
                if not isinstance(a,dict) or set(a)!={'origin_id','destination_id','multiplier','add_rate_per_min'}:
                    raise DomainError('INVALID_EVENT','需求调整字段非法')
                pair=a['origin_id'],a['destination_id']
                if pair in pairs or pair[0]==pair[1] or not set(pair)<=set(station_ids):
                    raise DomainError('INVALID_EVENT','事件OD必须有效且同事件内唯一')
                pairs.add(pair)
                if any(type(a[k]) not in (int,float) or not isfinite(a[k]) or a[k]<0
                       for k in ('multiplier','add_rate_per_min')):
                    raise DomainError('INVALID_EVENT','需求倍率和增量必须有限且非负')
        self.events.sort(key=lambda e:e['id'])

    def visible(self, now):
        return [deepcopy(e) | {'status': 'announced' if now<e['start_sec'] else
                ('active' if now<e['end_sec'] else 'ended')}
                for e in self.events if (e['announced_sec'] is not None and e['announced_sec']<=now)
                or e['start_sec']<=now]

    def closed_edges(self, at_sec, *, known_at=None):
        return frozenset(edge for e in self.events
                         if e['start_sec']<=at_sec<e['end_sec'] and
                         (known_at is None or e['start_sec']<=known_at or
                          (e['announced_sec'] is not None and e['announced_sec']<=known_at))
                         for edge in e['closed_edge_ids'])

    def known_timeline(self, now):
        filtered=deepcopy(self)
        filtered.events=[e for e in filtered.events if e['start_sec']<=now or
                         (e['announced_sec'] is not None and e['announced_sec']<=now)]
        return filtered

    def scenario(self, base, duration_sec, *, known_at=None):
        events=[e for e in self.events if known_at is None or e['start_sec']<=known_at or
                (e['announced_sec'] is not None and e['announced_sec']<=known_at)]
        base_map={(o['origin_id'],o['destination_id']):o for o in base['od_demands']}
        event_maps=[(e,{(a['origin_id'],a['destination_id']):a for a in e['demand_adjustments']}) for e in events]
        pairs=set(base_map)
        for _,mapping in event_maps:
            pairs.update(mapping)
        cuts={0,duration_sec}
        for od in base_map.values():
            for p in od['periods']:
                cuts.update((p['start_min']*60,p['end_min']*60))
        for e in events:
            cuts.update((e['start_sec'],e['end_sec']))
        cuts=sorted(cuts)
        demands=[]
        for pair in sorted(pairs):
            segments=[]
            for start,end in zip(cuts,cuts[1:]):
                rate=effective_rate(base_map[pair],start/60) if pair in base_map else Decimal(0)
                addition=Decimal(0)
                for e,mapping in event_maps:
                    if e['start_sec']<=start<e['end_sec'] and pair in mapping:
                        rate*=Decimal(str(mapping[pair]['multiplier']))
                        addition+=Decimal(str(mapping[pair]['add_rate_per_min']))
                rate+=addition
                if segments and segments[-1][2]==rate:
                    segments[-1]=(segments[-1][0],end,rate)
                else:
                    segments.append((start,end,rate))
            demands.append({'origin_id':pair[0],'destination_id':pair[1],'rate_per_min':1,
                            'periods':[{'start_min':a/60,'end_min':b/60,'multiplier':float(r)}
                                       for a,b,r in segments]})
        return deepcopy(base) | {'duration_min':duration_sec//60,'od_demands':demands}


class NetworkView:
    """A routes with actual closures; B queries only currently known closure schedules."""
    def __init__(self, query, timeline, clock, *, known_at=None):
        self.query,self.clock,self.known_at=query,clock,known_at
        # The predictor object must not retain even an attribute referencing hidden events.
        self.timeline=timeline if known_at is None else timeline.known_timeline(known_at)

    def route(self, source_id, destination_id, *, at_sec=None):
        at=self.clock() if at_sec is None else at_sec
        if self.known_at is not None and at<self.known_at:
            raise DomainError('INVALID_QUERY_TIME','预测不能查询过去的路网')
        return deepcopy(self.query(source_id,destination_id,
            closed_edge_ids=self.timeline.closed_edges(at,known_at=self.known_at)))


class OpenNetworkAdapter:
    """Explicit v1 adapter: never silently ignore closures while awaiting D's port."""
    def __init__(self, network):
        self.network=network

    def __call__(self, source_id, destination_id, *, closed_edge_ids):
        if closed_edge_ids:
            raise NotImplementedError('D/E: closure-aware route port is not yet frozen')
        return self.network.route(source_id,destination_id)
