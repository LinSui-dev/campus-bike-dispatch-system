"""全天运行对比：忙碌车辆排队（新）vs 只规划空闲车（旧）。

在含 A/D/B v2 代码的集成工作区根目录运行（如 origin/test/e-integration 的 worktree，替换为本分支的 v2_adapter.py）：
    PYTHONPATH=.:backend [MAXD=60] python queue_busy_compare.py greedy,min_cost_flow 42,43 [需求倍数]
需求倍数不为 1 时，复制 campus-class-day 并把所有 OD 基础率乘以该倍数。新场景照常叠加活动和修路事件（按时钟窗口生效），考试周只绑定 campus-class-day，不叠加。
"""
import sys, tempfile, pathlib
from fastapi.testclient import TestClient
import app.dispatch.v2_adapter as adapter
import app.main as main

PARAMS = {'duration_min': 930, 'step_sec': 60, 'ride_speed_kmh': 12, 'dispatch_speed_kmh': 10,
          'speed': 60, 'horizon_min': 30, 'safety_stock': 5, 'max_dispatch': int(__import__('os').environ.get('MAXD', 20))}
original = adapter.make_engine_planner

SCALE = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0

def run(queue_busy, algorithm, seed):
    main.make_engine_planner = lambda *a, **k: original(*a, queue_busy=queue_busy, **k)
    tmp = pathlib.Path(tempfile.mkdtemp())
    app = main.create_app(data_profile='campus', database_url='sqlite:///' + (tmp / 'x.db').as_posix(), auto_advance=False)
    with TestClient(app) as client:
        scenario_id = 'campus-class-day'
        if SCALE != 1.0:
            sc = client.get('/api/v1/scenarios/campus-class-day').json()
            sc = {k: v for k, v in sc.items() if k in ('name', 'start_minute', 'duration_min', 'description', 'od_demands')}
            sc.update(id='hi-day', name='高需求全天', is_preset=False)
            for od in sc['od_demands']:
                od['rate_per_min'] = od['rate_per_min'] * SCALE
            c = client.post('/api/v1/scenarios', json=sc)
            assert c.status_code == 201, c.text
            scenario_id = 'hi-day'
        r = client.post('/api/v1/v2/runs', json={'request_id': 'cmp', 'scenario_id': scenario_id,
                        'params': PARAMS, 'seed': seed, 'algorithm': algorithm, 'options': {'auto_dispatch': True}})
        assert r.status_code == 201, r.text
        run_id, flow = r.json()['run_id'], app.state.v2
        max_queue, idle_steps, total = 0, 0, 0
        while flow.state(run_id)['status'] == 'running':
            flow.advance()
            st = flow.state(run_id)
            max_queue = max(max_queue, len(st['fleet']['queue']))
            idle_steps += sum(v['status'] == 'idle' for v in st['fleet']['vehicles']); total += len(st['fleet']['vehicles'])
        f = flow.state(run_id)
        m, fm = f['metrics'], f['fleet']['metrics']
        failed = sum(r['borrow_failed'] for r in f['station_metrics'].values())
        queued_routes = sum(1 for rt in f['fleet']['routes'] if rt.get('queued_sec') is not None and rt.get('started_sec') and rt['started_sec'] > rt['queued_sec'])
        return dict(status=f['status'], failed=failed, requests=m['request_count'], shortage_min=round(m['shortage_station_min'], 2),
                    picked=fm['picked_quantity'], delivered=fm['delivered_quantity'], routes=len(f['fleet']['routes']),
                    waited_routes=queued_routes, max_queue=max_queue, queue_wait_sec=fm['queue_wait_sec'],
                    idle_share=round(idle_steps / total, 3), checks_with_routes=sum(bool(c.get('route_ids')) for c in f['auto_checks']))

for algorithm in sys.argv[1].split(','):
    for seed in map(int, sys.argv[2].split(',')):
        for qb in (False, True):
            print(algorithm, seed, 'queue_busy' if qb else 'idle_only', run(qb, algorithm, seed), flush=True)
