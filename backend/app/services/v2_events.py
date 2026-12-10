"""E integration glue: convert D's minute-of-day event examples into A's frozen v2 event DTOs.

D owns ``data/campus/event-examples-draft.json`` in minute-of-day units.  A's
``EventTimeline`` only accepts seconds on the run's own axis, an exact field set,
half-open windows and step-aligned boundaries.  This module is the only place
that knows both formats; it never invents demand, it only re-expresses D's draft.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DRAFT = ROOT / 'data' / 'campus' / 'event-examples-draft.json'

EVENT_NAMES = {
    'event-activity-in': '体育馆大型活动（入场）',
    'event-activity-out': '体育馆大型活动（散场）',
    'event-exam-week': '考试周（晚间）',
    'event-roadwork': '教学区道路施工',
}
KIND_NAMES = {'activity': '大型活动', 'exam_week': '考试周', 'road_closure': '道路施工'}


def event_name(event_id, kind):
    return EVENT_NAMES.get(event_id) or KIND_NAMES.get(kind, event_id)


def _window(scenario, minutes, step_sec):
    """Map an absolute minute-of-day window onto the run axis, or None if it does not fit."""
    start = (int(minutes[0]) - scenario['start_minute']) * 60
    end = (int(minutes[1]) - scenario['start_minute']) * 60
    duration = scenario['duration_min'] * 60
    if start < 0 or end > duration or start >= end or start % step_sec or end % step_sec:
        return None
    return start, end


def _od_adjustments(rows, *, multiplier=1.0):
    return [{'origin_id': row[0], 'destination_id': row[1], 'multiplier': multiplier,
             'add_rate_per_min': float(row[2])} for row in rows]


def _exam_adjustments(store, draft, scenario_id):
    base_id = draft['exam_week']['base_scenario_id']
    if scenario_id != base_id:
        return None
    base = store.scenario(base_id)
    merged = {(od['origin_id'], od['destination_id']): [0.7, 0.0] for od in base['od_demands']}
    for row in draft['exam_week']['additional_od']['od']:
        pair = (row[0], row[1])
        if pair in merged:
            merged[pair][1] = float(row[2])
        else:
            merged[pair] = [1.0, float(row[2])]
    return [{'origin_id': pair[0], 'destination_id': pair[1], 'multiplier': scale,
             'add_rate_per_min': addition} for pair, (scale, addition) in sorted(merged.items())]


def build_day_events(store, scenario, profile, step_sec=60):
    """Return (A-format events, {id: display name}) for a run, or ([], {})."""
    if profile != 'campus' or not DRAFT.is_file():
        return [], {}
    draft = json.loads(DRAFT.read_text(encoding='utf-8'))
    duration = scenario['duration_min'] * 60
    events, names = [], {}

    def add(event_id, kind, window, adjustments, closed=(), announced=None):
        start, end = window
        announced_sec = None if announced is None else max(0, min(start, announced))
        events.append({'id': event_id, 'kind': kind, 'start_sec': start, 'end_sec': end,
                       'announced_sec': announced_sec, 'demand_adjustments': adjustments,
                       'closed_edge_ids': list(closed)})
        names[event_id] = event_name(event_id, kind)

    activity = draft['activity']
    incoming = _window(scenario, activity['incoming']['window'], step_sec)
    if incoming:
        add('event-activity-in', 'activity', incoming,
            _od_adjustments(activity['incoming']['od']), announced=incoming[0] - 1800)
    outgoing = _window(scenario, activity['outgoing']['window'], step_sec)
    if outgoing:
        add('event-activity-out', 'activity', outgoing,
            _od_adjustments(activity['outgoing']['od']), announced=outgoing[0] - 1800)

    exam = _exam_adjustments(store, draft, scenario['id'])
    exam_window = _window(scenario, draft['exam_week']['additional_od']['window'], step_sec)
    if exam is not None and exam_window:
        add('event-exam-week', 'exam_week', exam_window, exam, announced=exam_window[0] - 1800)

    roadwork = draft['roadwork']
    closure = _window(scenario, roadwork['window'], step_sec)
    # 跨校区道路是两校区唯一通道，现实中不会整段封闭施工：无论数据怎么写都不封
    cross = {e['id'] for e in store.network['edges'] if e.get('cross_campus')}
    closed = [e for e in roadwork['closed_edge_ids'] if e not in cross]
    if closure and closed:
        add('event-roadwork', 'road_closure', closure, [], closed, announced=closure[0] - 1800)

    if any(event['end_sec'] > duration for event in events):
        return [], {}
    return events, names


def public_events(state_events, names):
    """Project A's visible event snapshots onto C's FlowEvent view model."""
    return [{'id': event['id'], 'name': names.get(event['id'], event_name(event['id'], event['kind'])),
             'kind': event['kind'], 'start_sec': event['start_sec'], 'end_sec': event['end_sec'],
             'status': event['status'], 'closed_edge_ids': list(event['closed_edge_ids'])}
            for event in state_events]
