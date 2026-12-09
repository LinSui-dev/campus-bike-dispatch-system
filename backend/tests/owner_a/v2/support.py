from copy import deepcopy
from contracts.python_interfaces import NetworkError
from ..conftest import snapshot, DispatchDouble
from app.engine.campus_flow_v2 import CampusFlowEngine
from app.engine.fleet_v2 import FleetExecutor


class QueryDouble:
    """Synthetic line distances; an explicit e1 detour/closure, not D's real network."""
    def __init__(self,stations,*,disconnect=False):
        self.stations=deepcopy(stations)
        self.calls=[]
        self.disconnect=disconnect

    def __call__(self,a,b,*,closed_edge_ids):
        self.calls.append((a,b,closed_edge_ids))
        x,y=self.stations[a]['x'],self.stations[b]['x']
        if self.disconnect and 'e1' in closed_edge_ids and a!=b:
            raise NetworkError('UNREACHABLE','TEST ONLY disconnected route')
        length=abs(x-y)
        detour='e1' in closed_edge_ids and a!=b
        polyline=[[x,0],[x,100],[y,100],[y,0]] if detour else [[x,0],[y,0]]
        return {'distance_m':length+(200 if detour else 0),'polyline':polyline}


class FixedNetwork:
    def __init__(self,query):
        self.query=query
    def route(self,a,b,*,at_sec=None):
        return self.query(a,b,closed_edge_ids=frozenset())


def config(stocks=(10,0,10,0),duration=10,algorithm='none'):
    c=snapshot(stocks,duration=duration)
    c['algorithm']=algorithm
    c['params'].update(dispatch_speed_kmh=36,step_sec=1)
    for i,s in enumerate(c['stations']):
        s.update(x=i*100,y=0,capacity=20)
    return c


def executor(stocks=(10,0,10,0),capacity=10,count=2):
    c=config(stocks)
    stations={s['id']:deepcopy(s) | {'stock':s['initial_stock'],'reserved_inbound':0} for s in c['stations']}
    query=QueryDouble(stations)
    fleet=FleetExecutor(stations,FixedNetwork(query),vehicles=[
        {'id':f'v{i+1}','capacity':capacity,'station_id':'s1'} for i in range(count)],
        speed_kmh=36,load_sec_per_bike=1,unload_sec_per_bike=1)
    return fleet,stations


def stop(station,action,quantity):
    return {'station_id':station,'action':action,'quantity':quantity}


def pair(identifier,quantity=2,source='s1',destination='s2',vehicle=None):
    p={'id':identifier,'stops':[stop(source,'pickup',quantity),stop(destination,'dropoff',quantity)]}
    if vehicle:
        p['vehicle_id']=vehicle
    return p


def engine(c=None,options=None,planner=None,*,disconnect=False):
    c=config() if c is None else c
    query=QueryDouble({s['id']:s for s in c['stations']},disconnect=disconnect)
    opts={'load_sec_per_bike':1,'unload_sec_per_bike':1} | (options or {})
    return CampusFlowEngine('v2-unit',c,query,DispatchDouble(),options=opts,planner=planner)


def event(identifier='activity',kind='activity',start=60,end=120,announced=None,adjustments=None,edges=None):
    return {'id':identifier,'kind':kind,'start_sec':start,'end_sec':end,'announced_sec':announced,
            'demand_adjustments':deepcopy(adjustments or []),'closed_edge_ids':deepcopy(edges or [])}
