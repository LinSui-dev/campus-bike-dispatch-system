"""Finite, deterministic multi-stop vehicle executor. A-internal draft; no HTTP or ORM."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal, ROUND_CEILING
from math import hypot

from contracts.python_interfaces import NetworkError
from app.engine.errors import DomainError
from app.services.scenario_merge import fingerprint


def positive_int(value, name):
    if type(value) is not int or value<=0:
        raise DomainError('INVALID_FLEET_PLAN',name+'须为正整数')


def position_on(polyline, fraction):
    lengths=[hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(polyline,polyline[1:])]
    distance=sum(lengths)*min(1,max(0,fraction))
    for a,b,length in zip(polyline,polyline[1:],lengths):
        if length and distance<=length:
            ratio=distance/length
            return [a[0]+ratio*(b[0]-a[0]),a[1]+ratio*(b[1]-a[1])]
        distance-=length
    return list(polyline[-1])


class FleetExecutor:
    def __init__(self, stations, network, *, vehicles=None, speed_kmh=10,
                 load_sec_per_bike=6, unload_sec_per_bike=6, invariant=None, end_sec=None,
                 max_dispatch=None, on_interval=None):
        self.stations,self.network=stations,network
        if not stations:
            raise DomainError('NO_ACTIVE_STATIONS','车队至少需要一个站点')
        if type(speed_kmh) not in (int,float) or not 0.1<=speed_kmh<=100:
            raise DomainError('INVALID_FLEET_CONFIG','车辆速度非法')
        positive_int(load_sec_per_bike,'装车秒数'); positive_int(unload_sec_per_bike,'卸车秒数')
        self.speed=speed_kmh
        self.load_seconds,self.unload_seconds=load_sec_per_bike,unload_sec_per_bike
        self.now,self.invariant=0,invariant
        self.end_sec=end_sec
        self.max_dispatch=max_dispatch
        self.on_interval=on_interval
        depot=min(stations)
        vehicles=deepcopy(vehicles if vehicles is not None else [
            {'id':f'vehicle-{i+1:03d}','capacity':20,'station_id':depot} for i in range(2)])
        self.vehicles={}
        for v in vehicles:
            if (not isinstance(v,dict) or set(v)!={'id','capacity','station_id'}
                or not isinstance(v['id'],str) or not v['id'] or v['id'] in self.vehicles
                or v['station_id'] not in stations):
                raise DomainError('INVALID_FLEET_CONFIG','车辆ID或初始站点非法')
            positive_int(v['capacity'],'车辆容量')
            self.vehicles[v['id']]=v | {'cargo':0,'status':'idle','route_id':None,'stop_index':0,
                'revision':0,'leg':None,'due_sec':None,'blocked_reason':None,'service_target':0}
        if not self.vehicles:
            raise DomainError('INVALID_FLEET_CONFIG','至少需要一辆调度车')
        self.routes,self.queue,self.receipts={},[],{}
        self.metrics={'picked_quantity':0,'delivered_quantity':0,'bike_m':0.0,
                      'empty_distance_m':0.0,'loaded_distance_m':0.0,'busy_vehicle_sec':0,
                      'blocked_vehicle_sec':0,'queue_wait_sec':0,'completed_routes':0}

    def claims(self, *, exclude=None, staged=False):
        """未完成的取送承诺。候车取车（带 not_before_sec 的取车）取的是届时才会停进来的车，
        不占用当前库存，单独统计：staged=True 时只返回这部分取车量。"""
        pickup,drop,later=Counter(),Counter(),Counter()
        for r in self.routes.values():
            if r['id']==exclude or r['status'] in ('completed','cancelled'):
                continue
            for s in r['stops']:
                if s['status']=='completed':
                    continue
                amount=s['quantity']-s['actual_quantity']
                if s['action']=='pickup' and s.get('not_before_sec') is not None:
                    later[s['station_id']]+=amount
                else:
                    (pickup if s['action']=='pickup' else drop)[s['station_id']]+=amount
        return later if staged else (pickup,drop)

    def _stops(self, stops, capacity, cargo=0):
        if not isinstance(stops,list) or not stops:
            raise DomainError('INVALID_FLEET_PLAN','路线至少包含一个停靠点')
        result=[]
        for s in stops:
            if (not isinstance(s,dict) or not {'station_id','action','quantity'}<=set(s)
                    or set(s)-{'station_id','action','quantity','estimated_arrival_sec','not_before_sec'} or
                    s['station_id'] not in self.stations or s['action'] not in ('pickup','dropoff')):
                raise DomainError('INVALID_FLEET_PLAN','停靠点字段或站点非法')
            eta=s.get('estimated_arrival_sec')
            if eta is not None and (type(eta) is not int or eta<0):
                raise DomainError('INVALID_FLEET_PLAN','预计到站时刻须为非负整数秒')
            ready=s.get('not_before_sec')
            if ready is not None and (type(ready) is not int or ready<0 or s['action']!='pickup'):
                raise DomainError('INVALID_FLEET_PLAN','候车时刻须为非负整数秒，且只用于取车')
            positive_int(s['quantity'],'取送数量')
            cargo+=s['quantity'] if s['action']=='pickup' else -s['quantity']
            if not 0<=cargo<=capacity:
                raise DomainError('INVALID_FLEET_PLAN','计划沿途载量为负或超过容量')
            result.append(deepcopy(s) | {'estimated_arrival_sec':eta,'not_before_sec':ready,'actual_quantity':0,'status':'pending',
                                        'arrival_sec':None,'arrival_delay_sec':None,'completed_sec':None})
        if cargo:
            raise DomainError('UNDROPPED_CARGO','路线必须安排送出全部已有及计划载货')
        return result

    def _check_claims(self, stops, pickup, drop):
        new_pickup,new_drop=Counter(),Counter()
        for s in stops:
            if s['action']=='pickup' and s.get('not_before_sec') is not None:
                if s['quantity']>self.stations[s['station_id']]['capacity']:
                    raise DomainError('STALE_FLEET_PLAN','候车取车量超过站点容量',status=409)
                continue    # 取的是届时停进来的车，不受当前库存约束
            (new_pickup if s['action']=='pickup' else new_drop)[s['station_id']]+=s['quantity']
        for station_id,q in new_pickup.items():
            if q>max(0,self.stations[station_id]['stock']-pickup[station_id]):
                raise DomainError('STALE_FLEET_PLAN','计划重复承诺或超出当前可用库存',status=409)
        for station_id,q in new_drop.items():
            s=self.stations[station_id]
            if q>max(0,s['capacity']-s['stock']-s['reserved_inbound']-drop[station_id]):
                raise DomainError('STALE_FLEET_PLAN','计划重复承诺或超出当前可用车位',status=409)
        pickup.update(new_pickup); drop.update(new_drop)

    def submit(self, request_id, plans):
        if not isinstance(request_id,str) or not request_id:
            raise DomainError('INVALID_REQUEST_ID','请求ID须为非空字符串')
        key=fingerprint(plans)
        if request_id in self.receipts:
            old,result=self.receipts[request_id]
            if old!=key:
                raise DomainError('IDEMPOTENCY_CONFLICT','相同请求ID不能更改车队计划',status=409)
            if isinstance(result,DomainError):
                raise result
            return deepcopy(result)
        try:
            if not isinstance(plans,list):
                raise DomainError('INVALID_FLEET_PLAN','路线必须为列表')
            pickup,drop=self.claims()
            staged=[]
            ids=set(self.routes)
            for p in plans:
                if (not isinstance(p,dict) or not {'id','stops'}<=set(p) or
                    set(p)-{'id','stops','vehicle_id'} or not isinstance(p['id'],str) or not p['id']
                    or p['id'] in ids or (p.get('vehicle_id') is not None and p['vehicle_id'] not in self.vehicles)):
                    raise DomainError('INVALID_FLEET_PLAN','路线ID、车辆或字段非法')
                ids.add(p['id'])
                capacity=(self.vehicles[p['vehicle_id']]['capacity'] if p.get('vehicle_id')
                          else min(v['capacity'] for v in self.vehicles.values()))
                stops=self._stops(p['stops'],capacity)
                self._check_claims(stops,pickup,drop)
                staged.append({'id':p['id'],'vehicle_id':p.get('vehicle_id'),'stops':stops,
                               'status':'queued','queued_sec':self.now,'started_sec':None,'ended_sec':None})
            self._budget([s for r in staged for s in r['stops']])
            before=deepcopy((self.vehicles,self.routes,self.queue,self.metrics))
            try:
                for r in staged:
                    self.routes[r['id']]=r
                    self.queue.append(r['id'])
                self._assign(self.now)
            except Exception:
                self.vehicles,self.routes,self.queue,self.metrics=before
                raise
            result={'request_id':request_id,'route_ids':[r['id'] for r in staged]}
            self.receipts[request_id]=key,deepcopy(result)
            return result
        except DomainError as exc:
            self.receipts[request_id]=key,exc
            raise

    def _assign(self, now):
        if self.end_sec is not None and now>=self.end_sec:
            return
        for v in sorted(self.vehicles.values(),key=lambda v:v['id']):
            if v['route_id'] is not None:
                continue
            eligible=next((r for r in self.queue if self.routes[r]['vehicle_id'] in (None,v['id'])),None)
            if eligible is None:
                continue
            self.queue.remove(eligible)
            r=self.routes[eligible]
            r.update(vehicle_id=v['id'],status='active',started_sec=now)
            self.metrics['queue_wait_sec']+=now-r['queued_sec']
            v.update(route_id=eligible,stop_index=0,revision=v['revision']+1)
            self._depart(v,now)

    def _budget(self, stops):
        if self.max_dispatch is not None and sum(s['quantity'] for s in stops if s['action']=='pickup')>self.max_dispatch:
            raise DomainError('INVALID_FLEET_PLAN','超过本批次max_dispatch取车量上限')

    def _stop(self,v):
        return self.routes[v['route_id']]['stops'][v['stop_index']]

    def _depart(self,v,now):
        s=self._stop(v)
        if self.end_sec is not None and now>=self.end_sec:
            v.update(status='route_waiting',due_sec=None,leg=None,blocked_reason='end_of_run')
            return
        if v['station_id']==s['station_id']:
            self._begin_service(v,now)
            return
        try:
            path=self.network.route(v['station_id'],s['station_id'],at_sec=now)
        except NetworkError as exc:
            if exc.code!='UNREACHABLE':
                raise
            v.update(status='blocked',blocked_reason='unreachable',due_sec=None,leg=None)
            s['status']='blocked'
            return
        seconds=max(1,int((Decimal(str(path['distance_m']))*Decimal('3.6')/
                          Decimal(str(self.speed))).to_integral_value(rounding=ROUND_CEILING)))
        v.update(status='loaded_travel' if v['cargo'] else 'empty_travel',blocked_reason=None,
                 due_sec=now+seconds,leg={'from_id':v['station_id'],'to_id':s['station_id'],
                 'depart_sec':now,'arrival_sec':now+seconds,'distance_m':path['distance_m'],
                 'polyline':deepcopy(path['polyline'])})
        s['status']='travelling'

    def _begin_service(self,v,now):
        s=self._stop(v)
        s['arrival_sec']=now if s['arrival_sec'] is None else s['arrival_sec']
        if s['estimated_arrival_sec'] is not None:
            s['arrival_delay_sec']=max(0,s['arrival_sec']-s['estimated_arrival_sec'])
        if self.end_sec is not None and now>=self.end_sec:
            v.update(status='route_waiting',due_sec=None,leg=None,blocked_reason='end_of_run')
            return
        ready=s.get('not_before_sec')
        if ready is not None and now<ready:
            # 提前到站候车：等到预定时刻再装车（此时上课前的到站高峰已把车送进站）
            v.update(status='staged',blocked_reason=None,leg=None,due_sec=ready)
            s['status']='waiting'
            return
        remaining=s['quantity']-s['actual_quantity']
        if s['action']=='pickup':
            amount=min(remaining,self.stations[s['station_id']]['stock'],v['capacity']-v['cargo'])
            status,seconds='loading',self.load_seconds
        else:
            station=self.stations[s['station_id']]
            free=station['capacity']-station['stock']-station['reserved_inbound']
            amount=min(remaining,v['cargo'],free)
            status,seconds='unloading',self.unload_seconds
            if amount==0 and v['cargo'] and remaining:
                v.update(status='blocked',blocked_reason='full_destination',due_sec=None,leg=None)
                s['status']='blocked'
                return
        v.update(status=status,blocked_reason=None,leg=None,service_target=amount,
                 due_sec=now+max(1,amount*seconds))
        s['status']='servicing'

    def _service_complete(self,v,now):
        s=self._stop(v)
        station=self.stations[s['station_id']]
        if s['action']=='pickup':
            actual=min(v['service_target'],station['stock'],v['capacity']-v['cargo'])
            station['stock']-=actual
            v['cargo']+=actual
            self.metrics['picked_quantity']+=actual
        else:
            free=station['capacity']-station['stock']-station['reserved_inbound']
            actual=min(v['service_target'],v['cargo'],free)
            station['stock']+=actual
            v['cargo']-=actual
            self.metrics['delivered_quantity']+=actual
        s['actual_quantity']+=actual
        if self.invariant:
            self.invariant()
        # A partial pickup ends this visit. Remaining delivery stays loaded until it can fit.
        if s['action']=='dropoff' and s['actual_quantity']<s['quantity'] and v['cargo']:
            v.update(status='blocked',blocked_reason='full_destination',due_sec=None)
            s['status']='blocked'
            return
        s.update(status='completed',completed_sec=now)
        v['stop_index']+=1
        if v['stop_index']==len(self.routes[v['route_id']]['stops']):
            if v['cargo']:
                raise RuntimeError('Route ended with unplanned cargo')
            self.routes[v['route_id']].update(status='completed',ended_sec=now)
            self.metrics['completed_routes']+=1
            v.update(status='idle',route_id=None,due_sec=None,leg=None,blocked_reason=None)
        else:
            self._depart(v,now)

    def _integrate(self,until):
        elapsed=until-self.now
        if elapsed<0:
            raise DomainError('INVALID_TIME','车队时间不能倒退')
        if elapsed and self.on_interval:
            self.on_interval(elapsed)
        for v in self.vehicles.values():
            if v['status']!='idle':
                self.metrics['busy_vehicle_sec']+=elapsed
            if v['status']=='blocked':
                self.metrics['blocked_vehicle_sec']+=elapsed
            leg=v['leg']
            if leg:
                distance=leg['distance_m']*elapsed/(leg['arrival_sec']-leg['depart_sec'])
                self.metrics['bike_m']+=distance*v['cargo']
                self.metrics['loaded_distance_m' if v['cargo'] else 'empty_distance_m']+=distance
        self.now=until

    def advance(self,now):
        if type(now) is not int or now<self.now:
            raise DomainError('INVALID_TIME','车队使用单调整数模拟秒')
        # Only pre-existing blocked visits retry once at this public boundary.
        blocked=[v for v in sorted(self.vehicles.values(),key=lambda v:v['id']) if v['status']=='blocked']
        while True:
            due=[v['due_sec'] for v in self.vehicles.values() if v['due_sec'] is not None and v['due_sec']<=now]
            if not due:
                break
            time=min(due)
            self._integrate(time)
            for v in sorted(self.vehicles.values(),key=lambda v:v['id']):
                if v['due_sec']!=time:
                    continue
                if v['leg']:
                    v['station_id']=v['leg']['to_id']
                    self._begin_service(v,time)
                elif v['status']=='staged':
                    self._begin_service(v,time)
                else:
                    self._service_complete(v,time)
            self._assign(time)
        self._integrate(now)
        for v in blocked:
            if v['status']=='blocked':
                if v['blocked_reason']=='unreachable':
                    self._depart(v,now)
                else:
                    self._begin_service(v,now)
        self._assign(now)
        self.check()

    def replan(self, request_id, vehicle_id, stops, expected_revision):
        if not isinstance(request_id,str) or not request_id or not isinstance(vehicle_id,str):
            raise DomainError('INVALID_REQUEST_ID','请求和车辆ID须为字符串')
        payload={'vehicle_id':vehicle_id,'stops':stops,'expected_revision':expected_revision}
        key=fingerprint(payload)
        cache_key=('replan',request_id)
        if cache_key in self.receipts:
            old,result=self.receipts[cache_key]
            if old!=key:
                raise DomainError('IDEMPOTENCY_CONFLICT','相同请求ID不能更改重规划',status=409)
            if isinstance(result,DomainError):
                raise result
            return deepcopy(result)
        try:
            if vehicle_id not in self.vehicles:
                raise DomainError('NOT_FOUND','车辆不存在',status=404)
            v=self.vehicles[vehicle_id]
            if type(expected_revision) is not int or expected_revision!=v['revision']:
                raise DomainError('STALE_ROUTE','车辆路线版本已变化',status=409)
            if v['route_id'] is None:
                raise DomainError('INVALID_STATE','空闲车辆没有可重规划的路线',status=409)
            locked=self._stop(v)
            remaining=locked['quantity']-locked['actual_quantity']
            cargo=(min(v['capacity'],v['cargo']+remaining) if locked['action']=='pickup'
                   else max(0,v['cargo']-remaining))
            tail=self._stops(stops,v['capacity'],cargo) if stops else []
            self._budget(tail)
            if not stops and cargo:
                raise DomainError('UNDROPPED_CARGO','新路线必须送出已有载货')
            pickup,drop=self.claims(exclude=v['route_id'])
            (pickup if locked['action']=='pickup' else drop)[locked['station_id']]+=remaining
            self._check_claims(tail,pickup,drop)
            route=self.routes[v['route_id']]
            route['stops']=route['stops'][:v['stop_index']+1]+tail
            v['revision']+=1
            result={'vehicle_id':vehicle_id,'revision':v['revision'],'locked_stop_index':v['stop_index']}
            self.receipts[cache_key]=key,deepcopy(result)
            return result
        except DomainError as exc:
            self.receipts[cache_key]=key,exc
            raise

    def check(self):
        for v in self.vehicles.values():
            if type(v['cargo']) is not int or not 0<=v['cargo']<=v['capacity']:
                raise RuntimeError('Vehicle capacity invariant violated')
        if self.invariant:
            self.invariant()

    def snapshot(self):
        vehicles=[]
        for v in sorted(self.vehicles.values(),key=lambda v:v['id']):
            item=deepcopy(v)
            if v['leg']:
                leg=v['leg']
                item['progress']=(self.now-leg['depart_sec'])/(leg['arrival_sec']-leg['depart_sec'])
                item['position']=position_on(leg['polyline'],item['progress'])
            else:
                station=self.stations[v['station_id']]
                item['position']=[station['x'],station['y']]
                item['progress']=0 if v['status']=='idle' else None
            vehicles.append(item)
        pickup,drop=self.claims()
        later=self.claims(staged=True)
        metrics=deepcopy(self.metrics)
        metrics['pending_queue_wait_sec']=sum(self.now-self.routes[r]['queued_sec'] for r in self.queue)
        metrics['total_queue_wait_sec']=metrics['queue_wait_sec']+metrics['pending_queue_wait_sec']
        metrics['fleet_utilization']=(metrics['busy_vehicle_sec']/(len(self.vehicles)*self.now)
                                      if self.now else None)
        return {'vehicles':vehicles,'routes':deepcopy(list(self.routes.values())),
                'queue':deepcopy(self.queue),'planning_claims':{'pickup':dict(pickup),'dropoff':dict(drop),
                                                                     'staged_pickup':dict(later)},
                'metrics':metrics}
