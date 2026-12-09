"""Export actual internal state transitions with explicit synthetic test ports for C/E Mock development."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from app.services.store import Store
from app.services.runtime_v2 import V2RunService
from .support import config,QueryDouble,DispatchDouble,pair,stop,event
from ..conftest import ROOT


def export(output):
    with TemporaryDirectory(prefix='owner-a-v2-') as directory:
        store=Store('sqlite:///'+(Path(directory)/'examples.db').as_posix())
        store.bootstrap(ROOT/'data/fixtures','fixture')
        service=V2RunService(store,lambda c:QueryDouble({s['id']:s for s in c['stations']}),DispatchDouble)
        try:
            events=[event('visible-activity',start=20,end=40,announced=0),
                    event('surprise-road','road_closure',start=5,end=20,edges=['e1'])]
            state=service.start('example',config(duration=1),options={'events':events,
                'load_sec_per_bike':1,'unload_sec_per_bike':1})
            run=state['run_id']
            multi={'id':'multi','stops':[stop('s1','pickup',4),stop('s2','dropoff',1),
                                        stop('s3','pickup',2),stop('s4','dropoff',5)]}
            service.routes(run,'fixed-routes',[multi,pair('second'),pair('queued')])
            states=[{'label':'accepted-two-busy-one-queued','state':service.state(run)}]
            for target in (4,6):
                while service.state(run)['sim_time_sec']<target:
                    service.advance()
                states.append({'label':f't{target}','state':service.state(run)})
            vehicle=service.state(run)['fleet']['vehicles'][0]
            service.replan(run,'tail-replace',vehicle['id'],[stop('s3','dropoff',3)],vehicle['revision'])
            states.append({'label':'replanned-current-stop-locked','state':service.state(run)})
            paused=service.control(run,{'action':'pause'})
            service.advance()
            assert service.state(run)==paused
            states.append({'label':'paused-no-position-change','state':paused})
            service.control(run,{'action':'resume'})
            for target in (14,20,40,60):
                while service.state(run)['sim_time_sec']<target:
                    service.advance()
                states.append({'label':f't{target}','state':service.state(run)})
            result={'test_only':True,'draft_schema':'a-v2-internal-1',
                    'limitations':'Synthetic line query and zero-demand estimator; not real B/D integration or a frozen HTTP/WS schema.',
                    'seed':42,'profile':'explicit owner_a/v2 synthetic ports','states':states}
            Path(output).parent.mkdir(parents=True,exist_ok=True)
            Path(output).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            print(f'Exported {len(states)} real executor snapshots (explicit test doubles): {output}')
        finally:
            service.close()
            store.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',required=True)
    export(parser.parse_args().output)
