from datetime import datetime

from research_energy_pro import cloud_runner as cr


def at(text):
    return datetime.fromisoformat(text + '+09:00')


def test_2026_sessions_are_unchanged():
    assert cr.live_sessions(at('2026-12-30T20:00:00')) == cr.EXPECTED


def test_2027_sessions_extend_without_changing_prefix():
    assert cr.live_sessions(at('2027-01-02T09:00:00')) == cr.EXPECTED
    now = at('2027-01-06T09:00:00')
    sessions = cr.live_sessions(now)
    assert sessions[:len(cr.EXPECTED)] == cr.EXPECTED
    assert sessions[len(cr.EXPECTED):] == ['20270104', '20270105', '20270106']
    assert cr.analysis_publication(now, sessions)[0][-1] == '20270105'


def test_frozen_research_default_stops_at_2026():
    assert cr.analysis_publication(at('2027-01-06T09:00:00'))[0][-1] == '20261229'


def test_scan_sync_day_advances_in_2027():
    from scan_smart_sync import target
    assert target(at('2027-01-06T09:00:00')) == '2027-01-05'
