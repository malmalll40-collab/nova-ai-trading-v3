import io
import json
import threading
from datetime import datetime

import nova_dispatch as d


def at(text):
    return datetime.fromisoformat(text + '+09:00')


class Reply(io.BytesIO):
    status = 204

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def fake(runs):
    posts = []

    def opener(request, timeout):
        if request.get_method() == 'POST':
            posts.append((request.full_url, json.loads(request.data)))
            return Reply()
        return Reply(json.dumps({'workflow_runs': runs}).encode())
    return posts, opener


def test_weekday_slot_dispatches_with_inputs():
    posts, opener = fake([])
    assert d.dispatch(at('2026-12-24T12:16:00'), 'x', opener) == 'ACCEPTED'
    assert posts[0][0].endswith('nova-post-release-forward.yml/dispatches')
    assert posts[0][1] == {'ref': 'main', 'inputs': {'mode': 'record'}}


def test_recent_dispatch_is_not_repeated():
    posts, opener = fake([{'created_at': '2026-12-24T09:14:00Z'}])
    assert d.dispatch(at('2026-12-24T18:15:00'), 'x', opener) == 'ALREADY_DISPATCHED'
    assert posts == []


def test_outside_slot_and_weekend_do_nothing():
    assert d.due(at('2026-12-24T18:21:00')) is None
    assert d.due(at('2026-12-26T18:15:00')) is None


def test_disabled_without_token(monkeypatch):
    monkeypatch.delenv('NOVA_DISPATCH_TOKEN', raising=False)
    assert d.start(threading.Event()) is False


def test_krx_archive_slots_continue_in_2027():
    for clock in ('08:03', '08:23', '19:31'):
        assert d.due(at('2027-01-04T%s:10' % clock))[1] == 'daily-krx-archive.yml'
