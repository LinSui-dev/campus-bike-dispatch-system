"""A's internal v2 engine; v1 API/State contract is deliberately untouched until E freezes v2."""
from copy import deepcopy
from importlib.metadata import version
import platform
from time import perf_counter
from contracts.python_interfaces import NetworkError
from app.engine.errors import DomainError
from app.engine.generator import generate_requests
from app.engine.simulation import Engine
from app.engine.events_v2 import EventTimeline, NetworkView
from app.engine.fleet_v2 import FleetExecutor
from app.services.validation import params_rules, scenario_rules


class CampusFlowEngine(Engine):
    def __init__(self, run_id, snapshot, query, dispatcher, *, options=None, planner=None, observer=None,
                 observe_interval_sec=300):
        options=deepcopy(options or {})
        allowed={'events','vehicles','load_sec_per_bike','unload_sec_per_bike',
                 'auto_dispatch','check_interval_sec','deviation_interval_sec'}
        if set(options)-allowed:
            raise DomainError('INVALID_V2_OPTIONS','未知v2内部配置字段')
        self.options=options
        self.planner=planner
        # 只读观察者：每个检查时刻拿到与规划器相同的输入（用于记录预测风险），不影响仿真
        self.observer=observer
        self.observe_interval=observe_interval_sec
        self.auto_enabled=options.get('auto_dispatch',False)
        self.check_interval=options.get('check_interval_sec',900)
        params_rules(snapshot['params'])
        if (type(self.auto_enabled) is not bool or type(self.check_interval) is not int
            or self.check_interval<=0 or self.check_interval%snapshot['params']['step_sec']):
            raise DomainError('INVALID_V2_OPTIONS','自动检查开关和周期非法或不对齐步长')
        if self.auto_enabled and snapshot['dispatch_times_sec']:
            raise DomainError('INVALID_V2_OPTIONS','自动检查和v1预设调度时间不能同时启用')
        station_map={s['id']:s for s in snapshot['stations']}
        if len(station_map)!=len(snapshot['stations']) or any(not s['active'] for s in station_map.values()):
            raise DomainError('INVALID_STATIONS','运行站点须唯一且启用')
        scenario_rules(snapshot['scenario'],station_map,snapshot['params']['duration_min'])
        self.timeline=EventTimeline(options.get('events',[]),snapshot['params']['duration_min']*60,
                                    station_map,{e['id'] for e in snapshot['network']['edges']})
        if any(e[k]%snapshot['params']['step_sec'] for e in self.timeline.events for k in ('start_sec','end_sec')):
            raise DomainError('INVALID_EVENT_TIME','事件生效和结束时刻必须对齐仿真步长，避免请求量化到生效前')
        self.now=0
        network=NetworkView(query,self.timeline,lambda:self.now)
        super().__init__(run_id,snapshot,network,dispatcher)
        self.config['versions'].update(engine='a-v2-internal-1',generator='poisson-exp-v1',
                                       python=platform.python_version(),networkx=version('networkx'))
        self.fleet=FleetExecutor(self.stations,network,vehicles=options.get('vehicles'),
            speed_kmh=self.params['dispatch_speed_kmh'],load_sec_per_bike=options.get('load_sec_per_bike',6),
            unload_sec_per_bike=options.get('unload_sec_per_bike',6),invariant=self.assert_invariants,
            end_sec=self.duration,max_dispatch=self.params['max_dispatch'],on_interval=self._fleet_interval)
        # Only A holds the actual realization (including unrevealed future events).
        actual=self.timeline.scenario(self.config['scenario'],self.duration)
        self.requests=generate_requests(actual,self.params,self.config['seed'])
        self.station_metrics={s:{'borrow_failed':0,'unreachable_requests':0,'shortage_sec':0} for s in self.stations}
        # 热力图用的逐站累计：[借车请求, 借车失败, 到站还车, 满站还不进]；heat_log 每步记一次
        self.heat={s:[0,0,0,0] for s in self.stations}
        self.heat_ids=sorted(self.stations)
        self.heat_log=[]
        self._full_station_sec=0
        self.auto_checks=[]
        self.v2_receipts={}
        self.assert_invariants()

    def assert_invariants(self):
        if not hasattr(self,'fleet'):
            return super().assert_invariants()
        cargo=sum(v['cargo'] for v in self.fleet.vehicles.values())
        parked=sum(s['stock'] for s in self.stations.values())
        valid=(parked+len(self.rides)+len(self.waiting)+cargo==self.total and
               not self.rides.keys() & self.waiting.keys() and
               self.metrics['request_count']==self.metrics['borrow_success']+self.metrics['borrow_failed'] and
               all(type(s['stock']) is int and 0<=s['stock']<=s['capacity'] and s['reserved_inbound']==0
                   for s in self.stations.values()) and
               all(type(v['cargo']) is int and 0<=v['cargo']<=v['capacity'] for v in self.fleet.vehicles.values()))
        if not valid:
            raise RuntimeError('v2 fleet/stock conservation invariant violated')

    def snapshot(self):
        state=super().snapshot()
        if not hasattr(self,'fleet'):
            return state
        state['contract_version']='unfrozen-v2'
        state['draft_schema']='a-v2-internal-1'
        state['fleet']=self.fleet.snapshot()
        cargo=sum(v['cargo'] for v in self.fleet.vehicles.values())
        state['vehicles']['transporting']=cargo
        state['metrics']['unfinished_transporting']=cargo
        state['metrics']['dispatch_quantity']=self.fleet.metrics['picked_quantity']
        state['metrics']['dispatch_cost_bike_m']=self.fleet.metrics['bike_m']
        state['events']=self.timeline.visible(self.now)
        state['station_metrics']=deepcopy(self.station_metrics)
        state['auto_checks']=deepcopy(self.auto_checks)
        state['context']['auto_dispatch']=self.auto_enabled
        state['context']['check_interval_sec']=self.check_interval
        return state

    def _known_scenario(self,now):
        # 合并后的需求只取决于“此刻已知哪些事件”，按已知事件集合缓存（合并一次约 50 ms）
        known=tuple(e['id'] for e in self.timeline.events if e['start_sec']<=now or
                    (e['announced_sec'] is not None and e['announced_sec']<=now))
        cache=self.__dict__.setdefault('_scenario_cache',{})
        if known not in cache:
            cache[known]=self.timeline.scenario(self.config['scenario'],self.duration,known_at=now)
        # 只读共享：下游（预测、事件叠加）都会先复制再修改
        return cache[known]

    def planner_input(self):
        now=self.now
        return {'state':self.snapshot(),
                'scenario':self._known_scenario(now),
                'params':deepcopy(self.params),
                'network':NetworkView(self.network.query,self.timeline,lambda:now,known_at=now)}

    def _deviation_due(self):
        # target_deviation 每算一次就要做一次全站预测；可按间隔计算（结束时总会再算一次）
        every=self.options.get('deviation_interval_sec')
        return (not every or self.now%every==0 or self.now>=self.duration
                or getattr(self,'status','running')!='running')

    def supply_demand(self):
        view=self.planner_input()
        return self.dispatcher.estimate(view['state'],view['scenario'],view['params'],view['network'])

    def _boundary_open(self):
        self.fleet.advance(self.now)
        # v2 transfers can complete between published boundaries: replace v1's step approximation.
        self.metrics['shortage_station_min']=sum(s['shortage_sec'] for s in self.station_metrics.values())/60
        self.metrics['full_station_min']=self._full_station_sec/60

    def _fleet_interval(self, elapsed):
        for station_id,station in self.stations.items():
            if station['stock']==0:
                self.station_metrics[station_id]['shortage_sec']+=elapsed
            if self.available(station_id)==0:
                self._full_station_sec+=elapsed

    def _first_return(self,station_id,ok):
        self.heat[station_id][2]+=1
        self.heat[station_id][3]+=int(not ok)

    def sample(self):
        super().sample()
        if not hasattr(self,'heat'):
            return
        row=(self.now,[list(self.heat[s]) for s in self.heat_ids])
        if self.heat_log and self.heat_log[-1][0]==self.now:
            self.heat_log[-1]=row
        else:
            self.heat_log.append(row)

    def _boundary_close(self):
        if self.observer is not None and self.now%self.observe_interval==0:
            try:
                self.observer(self.planner_input())
            except Exception:        # 观察者只用于展示，出错不能影响仿真
                pass
        if self.auto_enabled and self.now%self.check_interval==0:
            request_id=f'auto-{self.now:012d}'
            try:
                receipt=self.dispatch(request_id)
                result={'route_ids':receipt['route_ids']}
            except DomainError as exc:
                result={'error':exc.dto()}
            self.auto_checks.append({'sim_time_sec':self.now,**result})

    def _borrow_request(self,req):
        source=self.stations[req['origin_id']]
        self.heat[source['id']][0]+=1
        if source['stock']==0:
            self.heat[source['id']][1]+=1
            self.station_metrics[source['id']]['borrow_failed']+=1
            return super()._borrow_request(req)
        try:
            super()._borrow_request(req)
        except NetworkError as exc:
            if exc.code!='UNREACHABLE':
                raise
            # Base counts the request before querying the route, without yet removing a bike.
            self.metrics['borrow_failed']+=1
            self.heat[source['id']][1]+=1
            self.station_metrics[source['id']]['borrow_failed']+=1
            self.station_metrics[source['id']]['unreachable_requests']+=1

    def dispatch(self,request_id):
        if not isinstance(request_id,str) or not request_id:
            raise DomainError('INVALID_REQUEST_ID','请求ID须为非空字符串')
        if request_id in self.v2_receipts:
            result=self.v2_receipts[request_id]
            if isinstance(result,DomainError):
                raise result
            return deepcopy(result)
        try:
            if self.status not in ('running','paused'):
                raise DomainError('INVALID_STATE','已结束运行不能派车',status=409)
            started=perf_counter()
            if self.config['algorithm']=='none':
                plans=[]
            elif self.planner is None:
                raise NotImplementedError('E/B: v2 planning port is not frozen; inject a fixed test planner')
            else:
                plans=self.planner(self.planner_input())
            result=self.fleet.submit('dispatch:'+request_id,plans) | {'request_id':request_id}
            self.metrics['algorithm_compute_ms']+=(perf_counter()-started)*1000 if plans else 0
            self.record_command('dispatch',{'request_id':request_id},result)
            self.v2_receipts[request_id]=deepcopy(result)
            return result
        except DomainError as exc:
            self.v2_receipts[request_id]=exc
            raise

    def submit_routes(self,request_id,plans):
        if not isinstance(request_id,str) or not request_id:
            raise DomainError('INVALID_REQUEST_ID','请求ID须为非空字符串')
        if self.status not in ('running','paused'):
            raise DomainError('INVALID_STATE','已结束运行不能派车',status=409)
        result=self.fleet.submit('routes:'+request_id,plans) | {'request_id':request_id}
        # Fleet keeps the stable receipt; do not append the same logical command twice.
        if not any(c['action']=='routes' and c['payload']['request_id']==request_id for c in self.commands):
            self.record_command('routes',{'request_id':request_id,'plans':plans},result)
        return result

    def replan(self,request_id,vehicle_id,stops,expected_revision):
        if self.status not in ('running','paused'):
            raise DomainError('INVALID_STATE','已结束运行不能重规划',status=409)
        result=self.fleet.replan(request_id,vehicle_id,stops,expected_revision)
        if not any(c['action']=='replan' and c['payload']['request_id']==request_id for c in self.commands):
            self.record_command('replan',{'request_id':request_id,'vehicle_id':vehicle_id,
                                        'stops':stops,'expected_revision':expected_revision},result)
        return result
