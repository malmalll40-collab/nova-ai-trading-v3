"""Start existing GitHub workflows on time (GitHub's own schedule runs hours late).

Disabled until NOVA_DISPATCH_TOKEN is set. Only dispatches; workflows keep their own
calendar/time-window guards. No orders. The token is never logged.
"""
import json
import logging
import os
import threading
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
ROOT = 'https://api.github.com/repos/malmalll40-collab/nova-ai-trading-v3/actions/workflows/'
SLOTS = {
    # KRX archive: same slots as the Neon backup, whose date list ends 2026-12-30.
    '08:03': ('daily-krx-archive.yml', None),
    '08:23': ('daily-krx-archive.yml', None),
    '19:31': ('daily-krx-archive.yml', None),
    '11:45': ('nova-signal-search.yml', None),
    '12:15': ('nova-post-release-forward.yml', {'mode': 'record'}),
    '17:37': ('nova-auto-evidence.yml', None),
    '18:15': ('nova-core566.yml', None),
    '19:45': ('nova-signal-search.yml', None),
    '20:15': ('nova-core566.yml', None),
}
log = logging.getLogger('uvicorn.error')


def due(now):
    """Return (slot, workflow, inputs) within 5 minutes after a weekday slot."""
    if now.weekday() >= 5:
        return None
    for slot, (workflow, inputs) in SLOTS.items():
        start = now.replace(hour=int(slot[:2]), minute=int(slot[3:]), second=0, microsecond=0)
        if 0 <= (now - start).total_seconds() < 300:
            return slot, workflow, inputs
    return None


def dispatch(now, token, opener=urllib.request.urlopen):
    target = due(now)
    if not target:
        return None
    _, workflow, inputs = target
    headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
               'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'nova-dispatch'}
    listing = urllib.request.Request(
        ROOT + workflow + '/runs?branch=main&event=workflow_dispatch&per_page=5', headers=headers)
    with opener(listing, timeout=8) as response:
        runs = json.load(response)['workflow_runs']
    # A restart inside the slot must not dispatch twice.
    for run in runs:
        created = datetime.fromisoformat(run['created_at'].replace('Z', '+00:00'))
        if (now - created).total_seconds() < 600:
            return 'ALREADY_DISPATCHED'
    body = {'ref': 'main'}
    if inputs:
        body['inputs'] = inputs
    post = urllib.request.Request(ROOT + workflow + '/dispatches', method='POST',
                                  data=json.dumps(body).encode(), headers=headers)
    with opener(post, timeout=8) as response:
        return 'ACCEPTED' if response.status in (200, 204) else 'DISPATCH_FAILED'


def _loop(stop, token):
    done = set()
    while not stop.wait(30):
        now = datetime.now(KST)
        target = due(now)
        if not target or (now.date(), target[0]) in done:
            continue
        try:
            state = dispatch(now, token)
            done.add((now.date(), target[0]))
        except Exception as error:  # retried on the next tick while the slot is open
            state = 'ERROR ' + type(error).__name__ + ' ' + str(getattr(error, 'code', ''))
        log.info('NOVA_DISPATCH slot=%s workflow=%s state=%s', target[0], target[1], state)


def start(stop):
    token = os.getenv('NOVA_DISPATCH_TOKEN', '').strip()
    if not token:
        return False
    threading.Thread(target=_loop, args=(stop, token), daemon=True, name='nova-dispatch').start()
    log.info('NOVA_DISPATCH enabled')
    return True
