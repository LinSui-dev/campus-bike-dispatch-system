"""E cross-module v2 acceptance over the real HTTP adapter (D map, A engine, B dispatch, C DTO).

Runs use an isolated SQLite file and drive the owner thread synchronously so the
suite does not depend on wall-clock speed.  The browser path uses the same routes.
"""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.main import create_app

PARAMS = {'duration_min': 930, 'step_sec': 60, 'ride_speed_kmh': 12, 'dispatch_speed_kmh': 10,
          'speed': 60, 'horizon_min': 30, 'safety_stock': 5, 'max_dispatch': 20}
CLOSED = {'E045', 'E061', 'E058'}   # 教学区内部道路；跨校区道路不会封


def client_for(tmp_path, profile='campus'):
    app = create_app(data_profile=profile, database_url='sqlite:///' + (tmp_path / (profile + '.db')).as_posix(),
                     auto_advance=False)
    return app, TestClient(app)


def start_v2(client, *, request_id, scenario_id='campus-class-day', params=None, algorithm='greedy',
             auto_dispatch=True, seed=42):
    body = {'request_id': request_id, 'scenario_id': scenario_id, 'params': dict(params or PARAMS),
            'seed': seed, 'algorithm': algorithm, 'options': {'auto_dispatch': auto_dispatch}}
    response = client.post('/api/v1/v2/runs', json=body)
    assert response.status_code == 201, response.text
    return response.json()


def advance_to(flow, run_id, sim_time_sec):
    while True:
        state = flow.state(run_id)
        if state['sim_time_sec'] >= sim_time_sec or state['status'] != 'running':
            return state
        flow.advance()


def finish(flow, run_id):
    while flow.state(run_id)['status'] == 'running':
        flow.advance()
    return flow.state(run_id)


def test_v2_full_day_runs_through_http_with_events_and_fleet(tmp_path):
    app, client = client_for(tmp_path)
    with client:
        start = start_v2(client, request_id='e2e-full-day')
        assert start['contract_version'] == '1.1.0'
        assert start['v2_schema'] == '1.2.0'
        assert len(start['fleet']['vehicles']) == 2
        assert start['campusFlow']['autoDispatch'] is True
        assert start['campusFlow']['checkIntervalSec'] == 900
        assert start['campusFlow']['events'] == []          # nothing announced at 07:00
        run_id, flow = start['run_id'], app.state.v2

        announced = advance_to(flow, run_id, 20400)   # 12:40：13:00 的施工已公告
        roadwork = next(e for e in announced['events'] if e['id'] == 'event-roadwork')
        assert roadwork['status'] == 'announced' and set(roadwork['closed_edge_ids']) == CLOSED

        closed = advance_to(flow, run_id, 22200)      # 13:10：施工进行中
        active = next(e for e in closed['events'] if e['id'] == 'event-roadwork')
        assert active['status'] == 'active'
        public = client.get(f'/api/v1/runs/{run_id}/state').json()
        assert public['contract_version'] == '1.1.0'
        shown = next(e for e in public['campusFlow']['events'] if e['id'] == 'event-roadwork')
        assert set(shown['closed_edge_ids']) == CLOSED
        assert shown['name'] == '教学区道路施工'

        # Fleet positions come from the engine and move; statuses are A's frozen set.
        previous = {v['id']: tuple(v['position']) for v in public['campusFlow']['vehicles']}
        moved = False
        for _ in range(240):      # 13:10 起最多 4 小时内（含 14:00 上课高峰）调度车必须移动过
            flow.advance()
            current = flow.state(run_id)
            positions = {v['id']: tuple(v['position']) for v in current['fleet']['vehicles']}
            assert {v['status'] for v in current['fleet']['vehicles']} <= {
                'idle', 'empty_travel', 'loaded_travel', 'loading', 'unloading', 'blocked', 'route_waiting', 'staged'}
            if any(positions[vid] != previous[vid] for vid in positions):
                moved = True
                break
            previous = positions
        assert moved, '调度车位置在整个窗口内没有变化'

        both_busy = False
        while flow.state(run_id)['status'] == 'running':
            flow.advance()
            if all(vehicle['status'] != 'idle' for vehicle in flow.state(run_id)['fleet']['vehicles']):
                both_busy = True
        final = client.get(f'/api/v1/runs/{run_id}/state').json()
        assert final['status'] == 'completed' and final['sim_time_sec'] == 55800
        events = {e['id']: e['status'] for e in final['events']}
        assert events == {'event-activity-in': 'ended', 'event-activity-out': 'ended',
                          'event-exam-week': 'ended', 'event-roadwork': 'ended'}
        assert both_busy, '两辆调度车从未同时进入忙碌状态'
        assert final['fleet']['metrics']['picked_quantity'] > 0
        assert final['fleet']['metrics']['picked_quantity'] == final['fleet']['metrics']['delivered_quantity']
        assert final['metrics']['dispatch_quantity'] == final['fleet']['metrics']['picked_quantity']
        assert max(len(route['stops']) for route in final['fleet']['routes']) >= 3
        assert all(stop['actual_quantity'] == stop['quantity']
                   for route in final['fleet']['routes'] for stop in route['stops']
                   if stop['status'] == 'completed')
        shortage = {sid for sid, row in final['station_metrics'].items() if row['shortage_sec'] > 0}
        assert shortage and final['metrics']['shortage_station_min'] > 0
        assert sum(row['borrow_failed'] for row in final['station_metrics'].values()) > 0
        assert any(stop['station_id'] in shortage and stop['action'] == 'dropoff'
                   and stop['actual_quantity'] > 0
                   for route in final['fleet']['routes'] for stop in route['stops'])
        # 施工只封校区内部道路，所有站点仍可绕行到达
        assert sum(row['unreachable_requests'] for row in final['station_metrics'].values()) == 0
        assert len(final['auto_checks']) == 62
        assert any(check.get('route_ids') for check in final['auto_checks'])

        # The completed run is saved and remains readable; the runtime slot is released.
        assert client.get('/api/v1/runtime').json() == {'mode': 'idle', 'run_id': None, 'batch_id': None}
        assert client.get(f'/api/v1/runs/{run_id}/state').status_code == 200
        assert app.state.v2.history(run_id)['status'] == 'completed'


def test_v2_scenario_merge_http_contract(tmp_path):
    _app, client = client_for(tmp_path)
    with client:
        request = {'source_ids': ['morning', 'lunch'], 'start_minute': 420, 'duration_min': 360}
        preview = client.post('/api/v1/scenarios/merge/preview', json=request)
        assert preview.status_code == 200, preview.text
        body = preview.json()
        assert body['source_ids'] == ['lunch', 'morning']
        assert body['expected_requests'] > 0 and body['od_demands']

        duplicate = client.post('/api/v1/scenarios/merge/preview',
                                json={**request, 'source_ids': ['morning', 'morning']})
        assert duplicate.status_code == 400 and duplicate.json()['code'] == 'DUPLICATE_SOURCE'
        outside = client.post('/api/v1/scenarios/merge/preview',
                              json={'source_ids': ['lunch'], 'start_minute': 0, 'duration_min': 30})
        assert outside.status_code == 400 and outside.json()['code'] == 'OUT_OF_RANGE'

        created = client.post('/api/v1/scenarios/merge', json={
            'id': 'e2e-merged', 'name': 'E2E 合并', **request,
            'source_fingerprint': body['source_fingerprint']})
        assert created.status_code == 201, created.text
        assert created.json()['id'] == 'e2e-merged' and created.json()['is_preset'] is False
        ids = {item['id'] for item in client.get('/api/v1/scenarios').json()['items']}
        assert 'e2e-merged' in ids

        stale = client.post('/api/v1/scenarios/merge', json={
            'id': 'e2e-stale', 'name': 'x', **request, 'source_fingerprint': '0' * 64})
        assert stale.status_code == 409 and stale.json()['code'] == 'SOURCE_CHANGED'


def test_v2_control_stream_and_reset(tmp_path):
    app, client = client_for(tmp_path)
    with client:
        params = dict(PARAMS, duration_min=30)
        start = start_v2(client, request_id='e2e-control', scenario_id='morning', params=params,
                         algorithm='min_cost_flow', auto_dispatch=False)
        run_id = start['run_id']
        assert client.get('/api/v1/runtime').json()['run_id'] == run_id

        with client.websocket_connect(f'/ws/runs/{run_id}') as socket:
            first = socket.receive_json()
            assert first['type'] == 'state' and first['run_id'] == run_id

        paused = client.post(f'/api/v1/runs/{run_id}/control', json={'action': 'pause'})
        assert paused.status_code == 200 and paused.json()['status'] == 'paused'
        frame = paused.json()['sim_time_sec']
        app.state.v2.advance()
        assert client.get(f'/api/v1/runs/{run_id}/state').json()['sim_time_sec'] == frame

        speed = client.post(f'/api/v1/runs/{run_id}/control', json={'action': 'speed', 'value': 600})
        assert speed.json()['context']['current_speed'] == 600
        resumed = client.post(f'/api/v1/runs/{run_id}/control', json={'action': 'resume'})
        assert resumed.json()['status'] == 'running'

        supply = client.get(f'/api/v1/runs/{run_id}/supply-demand')
        assert supply.status_code == 200 and supply.json()['estimator_version'] == 'fluid-v2'
        manual = client.post(f'/api/v1/runs/{run_id}/dispatch', json={'request_id': 'manual-1'})
        assert manual.status_code == 200 and manual.json()['request_id'] == 'manual-1'
        assert supply.json()['now_sec'] <= manual.json()['supply_demand']['now_sec']

        busy = client.post('/api/v1/v2/runs', json={
            'request_id': 'e2e-control-2', 'scenario_id': 'morning', 'params': params,
            'seed': 42, 'algorithm': 'greedy', 'options': {'auto_dispatch': True}})
        assert busy.status_code == 409 and busy.json()['code'] == 'BUSY'

        stopped = client.post(f'/api/v1/runs/{run_id}/control', json={'action': 'stop'})
        assert stopped.status_code == 200 and stopped.json()['status'] == 'stopped'
        assert app.state.v2.history(run_id)['status'] == 'stopped'
        assert client.get('/api/v1/runtime').json()['mode'] == 'idle'

        reset = client.post(f'/api/v1/runs/{run_id}/control', json={'action': 'reset', 'save': False})
        assert reset.json() == {'mode': 'idle', 'saved': True, 'run_id': run_id}
        assert client.get('/api/v1/runtime').json()['mode'] == 'idle'
        assert client.get(f'/api/v1/runs/{run_id}/state').status_code == 404


def test_v2_manual_queue_releases_after_both_vehicles_finish(tmp_path):
    """A's executor queues a third route while both vehicles are busy, then assigns it."""
    app, client = client_for(tmp_path)
    with client:
        start = start_v2(client, request_id='e2e-queue', scenario_id='morning',
                         params=dict(PARAMS, duration_min=60), algorithm='none', auto_dispatch=False)
        run_id, flow = start['run_id'], app.state.v2
        flow.routes(run_id, 'queue-1', [
            {'id': 'q1', 'vehicle_id': 'vehicle-001', 'stops': [
                {'station_id': 'M01', 'action': 'pickup', 'quantity': 2},
                {'station_id': 'M04', 'action': 'dropoff', 'quantity': 2}]},
            {'id': 'q2', 'vehicle_id': 'vehicle-002', 'stops': [
                {'station_id': 'E01', 'action': 'pickup', 'quantity': 2},
                {'station_id': 'E03', 'action': 'dropoff', 'quantity': 2}]},
            {'id': 'q3', 'stops': [
                {'station_id': 'M10', 'action': 'pickup', 'quantity': 2},
                {'station_id': 'M13', 'action': 'dropoff', 'quantity': 2}]},
        ])
        state = flow.state(run_id)
        assert len(state['fleet']['queue']) == 1
        assert {route['status'] for route in state['fleet']['routes']} == {'active', 'queued'}

        final = finish(flow, run_id)
        assert final['fleet']['queue'] == []
        assert {route['status'] for route in final['fleet']['routes']} == {'completed'}
        assert final['fleet']['metrics']['queue_wait_sec'] > 0
        assert final['fleet']['metrics']['picked_quantity'] == 6
        assert final['fleet']['metrics']['picked_quantity'] == final['fleet']['metrics']['delivered_quantity']
        assert all(stop['actual_quantity'] == stop['quantity']
                   for route in final['fleet']['routes'] for stop in route['stops'])


def test_v2_manual_replan_keeps_current_stop_and_replaces_tail(tmp_path):
    """A's replan keeps the current leg/stop and only replaces the not-started tail."""
    app, client = client_for(tmp_path)
    with client:
        start = start_v2(client, request_id='e2e-replan', scenario_id='morning',
                         params=dict(PARAMS, duration_min=120), algorithm='none', auto_dispatch=False)
        run_id, flow = start['run_id'], app.state.v2
        flow.routes(run_id, 'replan-base', [{
            'id': 'r1', 'vehicle_id': 'vehicle-001', 'stops': [
                {'station_id': 'M01', 'action': 'pickup', 'quantity': 4, 'estimated_arrival_sec': 0},
                {'station_id': 'M04', 'action': 'dropoff', 'quantity': 2, 'estimated_arrival_sec': 180},
                {'station_id': 'M10', 'action': 'pickup', 'quantity': 2, 'estimated_arrival_sec': 420},
                {'station_id': 'E04', 'action': 'dropoff', 'quantity': 4, 'estimated_arrival_sec': 900}],
        }])
        for _ in range(3):
            flow.advance()
        state = flow.state(run_id)
        vehicle = next(v for v in state['fleet']['vehicles'] if v['id'] == 'vehicle-001')
        assert vehicle['status'] == 'loaded_travel' and vehicle['cargo'] == 4
        result = flow.replan(run_id, 'replan-1', 'vehicle-001', [
            {'station_id': 'M10', 'action': 'pickup', 'quantity': 2},
            {'station_id': 'E04', 'action': 'dropoff', 'quantity': 4},
        ], vehicle['revision'])
        assert result['locked_stop_index'] == 1
        route = next(r for r in flow.state(run_id)['fleet']['routes'] if r['id'] == 'r1')
        assert [stop['station_id'] for stop in route['stops']] == ['M01', 'M04', 'M10', 'E04']
        assert route['stops'][0]['status'] == 'completed'
        assert route['stops'][1]['status'] == 'travelling'

        final = finish(flow, run_id)
        route = next(r for r in final['fleet']['routes'] if r['id'] == 'r1')
        assert [stop['actual_quantity'] for stop in route['stops']] == [4, 2, 2, 4]
        assert final['fleet']['metrics']['picked_quantity'] == 6
        assert final['fleet']['metrics']['picked_quantity'] == final['fleet']['metrics']['delivered_quantity']


def test_v2_fixture_profile_matches_browser_contract(tmp_path):
    _app, client = client_for(tmp_path, profile='fixture')
    with client:
        scenario = client.get('/api/v1/scenarios').json()['items'][0]
        params = dict(PARAMS, duration_min=scenario['duration_min'])
        start = start_v2(client, request_id='e2e-fixture', scenario_id=scenario['id'], params=params,
                         auto_dispatch=False)
        assert start['contract_version'] == '1.1.0'
        assert len(start['campusFlow']['vehicles']) == 2
        assert start['campusFlow']['events'] == []
        assert start['campusFlow']['autoDispatch'] is False
        assert json.loads(json.dumps(start)) == start     # pure JSON DTO, no Python objects
