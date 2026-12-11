"""Internal v2 application service, ready for a thin adapter after E freezes contracts.

Use in an independent app/process/DB; do not attach this unfrozen state to v1 HTTP routes.
One service owns its slot, all stepping/controls/merging share one RLock.
"""
from copy import deepcopy
import bisect
import threading
import time
from uuid import uuid4
from sqlalchemy import select,insert
from app.engine.campus_flow_v2 import CampusFlowEngine
from app.engine.errors import DomainError
from app.models.flow_v2 import metadata,flow_runs
from app.services.runtime import dependency_error
from app.services.scenario_merge import ScenarioMergeService, fingerprint
from app.services.store import utc_now
from app.services.validation import validate


class V2RunService:
    def __init__(self,store,query_factory,dispatcher_factory,*,planner=None,auto_advance=False):
        self.store,self.query_factory,self.dispatcher_factory=store,query_factory,dispatcher_factory
        self.planner=planner
        self.lock=threading.RLock()
        self.mode,self.run_id='idle',None
        self.engines,self.created,self.configs,self.options,self.states={},{},{},{},{}
        self.saved=set()
        self.receipts,self.reset_receipts={},{}
        self.save_error=None
        self.shutdown=threading.Event()
        self.worker=None
        self.next_tick=0
        # 显示缓冲：计算线程最多领先画面 LOOKAHEAD_SEC 秒（按当前倍速折算为仿真时间），
        # 画面按真实时钟匀速推进并从逐步快照中取帧。规划这类较慢的步骤被缓冲吸收，画面不再停顿。
        self.display={}
        metadata.create_all(store.engine)
        self.scenarios=ScenarioMergeService(self)
        if auto_advance:
            self.worker=threading.Thread(target=self._work,name='v2-owner',daemon=True)
            self.worker.start()
            self.presenter=threading.Thread(target=self._present,name='v2-display',daemon=True)
            self.presenter.start()

    def close(self):
        self.shutdown.set()
        if self.worker:
            self.worker.join()
            self.presenter.join()
        # Incomplete experiments are never persisted by shutdown.

    def idle(self):
        if self.mode!='idle':
            raise DomainError('BUSY','v2运行或待处理保存失败占用运行槽',status=409)

    def _release(self):
        self.mode,self.run_id,self.save_error='idle',None,None

    def _engine(self,run_id):
        if run_id not in self.engines:
            raise DomainError('NOT_FOUND','v2运行不在内存中',status=404)
        return self.engines[run_id]

    def runtime(self):
        with self.lock:
            return {'draft_schema':'a-v2-internal-1','mode':self.mode,'run_id':self.run_id}

    def _sample(self,engine):
        snapshot=engine.snapshot()
        samples=self.states[engine.run_id]
        if samples and samples[-1]['seq']==snapshot['seq']:
            samples[-1]=snapshot
        else:
            samples.append(snapshot)
        return snapshot

    def start(self,request_id,config,*,options=None,planner=None,observer=None,observe_interval_sec=300):
        validate('ConfigSnapshot',config)
        options=deepcopy(options or {})
        payload=fingerprint({'config':config,'options':options})
        if not isinstance(request_id,str) or not request_id:
            raise DomainError('INVALID_REQUEST_ID','请求ID不能为空')
        with self.lock:
            if request_id in self.receipts:
                old,result=self.receipts[request_id]
                if old!=payload:
                    raise DomainError('IDEMPOTENCY_CONFLICT','相同ID不能更改v2创建请求',status=409)
                if isinstance(result,DomainError):
                    raise result
                return deepcopy(result)
            try:
                self.idle()
                self.mode='interactive'
                run_id=str(uuid4())
                engine=CampusFlowEngine(run_id,config,self.query_factory(deepcopy(config)),
                    self.dispatcher_factory(),options=options,planner=planner or self.planner,observer=observer,
                    observe_interval_sec=observe_interval_sec)
                engine.step()
                engine.record_command('start',{'request_id':request_id},{'run_id':run_id})
                self.run_id=run_id
                self.engines[run_id],self.created[run_id]=engine,utc_now()
                self.configs[run_id],self.options[run_id]=deepcopy(engine.config),options
                self.states[run_id]=[]
                if self.worker:
                    self.display[run_id]=0.0
                self.next_tick=time.monotonic()+engine.step_sec/engine.current_speed
                result=self._sample(engine)
                self.receipts[request_id]=payload,deepcopy(result)
                return result
            except Exception as exc:
                # A rejected BUSY request must never release another experiment's slot.
                if self.run_id is None:
                    self._release()
                error=dependency_error(exc)
                self.receipts[request_id]=payload,error
                raise error from exc

    def state(self,run_id):
        with self.lock:
            return self._engine(run_id).snapshot()

    def dispatch(self,run_id,request_id):
        with self.lock:
            engine=self._engine(run_id)
            result=engine.dispatch(request_id)
            self._sample(engine)
            self.flush(run_id)
            return result

    def supply_demand(self,run_id):
        with self.lock:
            return self._engine(run_id).supply_demand()

    def routes(self,run_id,request_id,plans):
        with self.lock:
            engine=self._engine(run_id)
            result=engine.submit_routes(request_id,plans)
            self._sample(engine)
            return result

    def replan(self,run_id,request_id,vehicle_id,stops,expected_revision):
        with self.lock:
            engine=self._engine(run_id)
            result=engine.replan(request_id,vehicle_id,stops,expected_revision)
            self._sample(engine)
            return result

    def _save(self,engine):
        if engine.run_id in self.saved:
            return
        if engine.status not in ('completed','stopped'):
            raise DomainError('INVALID_STATE','只能保存完成或已停止的v2运行',status=409)
        try:
            self._write_result(engine)
            self.saved.add(engine.run_id)
            self.save_error=None
        except Exception as exc:
            self.save_error=DomainError('SAVE_FAILED','v2保存失败；保留内存与运行槽供重试或舍弃',status=500)
            raise self.save_error from exc

    def _write_result(self,engine):
        """Transaction seam for real rollback failure injection."""
        with self.store.engine.begin() as db:
            if db.execute(select(flow_runs.c.id).where(flow_runs.c.id==engine.run_id)).first():
                return
            db.execute(insert(flow_runs).values(id=engine.run_id,status=engine.status,
                config_json=self.configs[engine.run_id],options_json=self.options[engine.run_id],
                states_json=self.states[engine.run_id],commands_json=engine.commands,
                created_at=self.created[engine.run_id],ended_at=utc_now()))
            self._after_write(db,engine)

    def _after_write(self,db,engine):
        """Empty transaction hook used only by failure injection tests."""

    def advance(self):
        with self.lock:
            if self.run_id is None or self.save_error:
                return
            engine=self._engine(self.run_id)
            if engine.status!='running':
                return
            try:
                engine.step()
                self._sample(engine)
            except Exception as exc:
                engine.status='aborted'
                engine.record_command('abort',{},dependency_error(exc).dto())
                self._sample(engine)
                self._release()
                return
            if engine.status=='completed':
                try:
                    self._save(engine)
                except DomainError:
                    return
                self._release()

    def control(self,run_id,command):
        validate('Control',command)
        with self.lock:
            action=command['action']
            if action=='reset' and run_id in self.reset_receipts:
                save,result=self.reset_receipts[run_id]
                if save!=command['save']:
                    raise DomainError('IDEMPOTENCY_CONFLICT','重置保存选择与先前请求不同',status=409)
                return deepcopy(result)
            engine=self._engine(run_id)
            if action in ('pause','resume','speed'):
                if engine.status not in ('running','paused') or run_id!=self.run_id:
                    raise DomainError('INVALID_STATE','只能控制活动v2运行',status=409)
                status={'pause':'paused','resume':'running'}.get(action,engine.status)
                if action in ('pause','resume') and status==engine.status:
                    return engine.snapshot()
                engine.status=status
                if action=='speed':
                    engine.current_speed=command['value']
                self.next_tick=time.monotonic()+engine.step_sec/engine.current_speed
                engine.record_command(action,command,{'status':engine.status,'current_speed':engine.current_speed})
                return self._sample(engine)
            if action=='stop' and run_id in self.saved:
                return engine.snapshot()
            should_save=action=='stop' or command['save']
            if engine.status=='aborted' and should_save:
                raise DomainError('INVALID_STATE','异常v2运行不能保存',status=409)
            if engine.status in ('running','paused'):
                engine.status='stopped'
            self.flush(run_id)
            if not engine.commands or engine.commands[-1]['action']!=action or engine.commands[-1]['payload']!=command:
                engine.record_command(action,command,{'status':engine.status,'save_requested':should_save})
            self._sample(engine)
            if should_save:
                self._save(engine)
            if self.run_id==run_id:
                self._release()
            if action=='reset':
                result={'mode':'idle','saved':run_id in self.saved,'run_id':run_id}
                self.reset_receipts[run_id]=command['save'],deepcopy(result)
                del self.engines[run_id]
                return result
            return engine.snapshot()

    def history(self,run_id):
        with self.lock,self.store.engine.connect() as db:
            row=db.execute(select(flow_runs).where(flow_runs.c.id==run_id)).mappings().first()
            if row is None:
                raise DomainError('NOT_FOUND','v2历史不存在',status=404)
            return deepcopy(dict(row))

    LOOKAHEAD_SEC=1.5

    def _work(self):
        """计算线程：只要领先画面不足缓冲量就继续推进（不按真实时钟限速）。"""
        while not self.shutdown.is_set():
            busy=False
            with self.lock:
                if self.run_id and not self.save_error:
                    engine=self._engine(self.run_id)
                    shown=self.display.get(engine.run_id,engine.now)
                    if engine.status=='running' and engine.now<shown+engine.current_speed*self.LOOKAHEAD_SEC:
                        self.advance()
                        busy=True
            if not busy:
                self.shutdown.wait(0.01)

    def _present(self):
        """显示线程：按倍速匀速推进画面时刻，不超过已算出的最新一步；不需要引擎锁。"""
        last=time.monotonic()
        while not self.shutdown.wait(0.02):
            now=time.monotonic()
            dt,last=now-last,now
            for run_id,shown in list(self.display.items()):
                engine=self.engines.get(run_id)
                samples=self.states.get(run_id)
                if engine is None or not samples:
                    self.display.pop(run_id,None)
                    continue
                latest=samples[-1]['sim_time_sec']
                playing=engine.status=='running' or (engine.status=='completed' and shown<latest)
                if playing:
                    self.display[run_id]=min(latest,shown+dt*engine.current_speed)

    def flush(self,run_id):
        """画面立即追上计算进度（单步、立即规划、结束等操作之后）。"""
        if run_id in self.display and run_id in self.engines:
            self.display[run_id]=float(self.engines[run_id].now)

    def view(self,run_id):
        """当前画面对应的快照。有显示缓冲时不取引擎锁，规划进行中也能立即返回。"""
        shown=self.display.get(run_id)
        if shown is None:
            with self.lock:
                return self._engine(run_id).snapshot()
        engine=self._engine(run_id)
        samples=self.states.get(run_id) or []
        if not samples:
            with self.lock:
                return engine.snapshot()
        i=bisect.bisect_right(samples,shown,key=lambda s:s['sim_time_sec'])-1
        frame=samples[max(i,0)]
        status=engine.status
        if status=='completed' and frame['sim_time_sec']<samples[-1]['sim_time_sec']:
            status='running'          # 计算已结束，画面还在播放
        return frame|{'status':status,'context':frame['context']|{'current_speed':engine.current_speed}}

    def run_once(self,request_id,config,*,options=None):
        """Internal synchronous single-run callback. v2 batch slot/wire DTO awaits E/B agreement."""
        state=self.start(request_id,config,options=options)
        run_id=state['run_id']
        while self.state(run_id)['status']=='running':
            self.advance()
        if self.save_error:
            raise self.save_error
        state=self.state(run_id)
        if state['status']!='completed':
            raise DomainError('RUN_ABORTED','v2单次运行未正常完成',status=500)
        return {'run_id':run_id,'summary':state['metrics']}
