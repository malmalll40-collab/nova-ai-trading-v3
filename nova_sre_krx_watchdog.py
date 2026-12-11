"""Independent KRX dispatch guard. Disabled by default; no provider or order IO.
Run on ONE independently scheduled host with a persistent local claim database.
The existing GitHub workflow and server retain all admission and durable guards.
"""
import argparse
import json
import os
import sqlite3
from datetime import datetime, time, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from krx_publication import KST, local, latest_published

ROOT = "https://api.github.com/repos/malmalll40-collab/nova-ai-trading-v3"
WORKFLOW = "/actions/workflows/daily-krx-archive.yml"
ACTIVE = {"queued", "in_progress", "waiting", "requested", "pending"}
RELEVANT = {"schedule", "workflow_dispatch"}

def decision(now, sessions, archive_rows, slots, runs):
    now = local(now)
    if now.date() not in sessions or not time(8,30) <= now.time() < time(8,40):
        return "OUTSIDE_RECOVERY_WINDOW"
    target = latest_published(now, sessions)
    if target is None or target >= now.date():
        return "PUBLICATION_UNVERIFIED"
    if type(archive_rows) is not int or archive_rows < 0:
        return "ARCHIVE_UNVERIFIED"
    if archive_rows:
        return "ARCHIVE_EXISTS_VERIFY_STAGE"
    if not isinstance(slots, list) or not isinstance(runs, list):
        return "EVIDENCE_UNVERIFIED"
    if slots:
        return "EXISTING_DURABLE_SLOT_HOLD"
    for run in runs:
        if not isinstance(run, dict) or not isinstance(run.get("status"), str) or not isinstance(run.get("event"), str):
            return "EVIDENCE_UNVERIFIED"
        if run["status"] in ACTIVE:
            return "ACTIVE_RUN_HOLD"
        if run["event"] in RELEVANT:
            return "EXISTING_RUN_HOLD"
        if run["status"] != "completed":
            return "EVIDENCE_UNVERIFIED"
    return "ELIGIBLE_DISPATCH_ONLY"

def claim(path, day):
    # Local persistent claim prevents repeats even after an ambiguous HTTP result.
    # Never delete/reset automatically. One host/volume only.
    with sqlite3.connect(path, timeout=5) as db:
        db.execute("CREATE TABLE IF NOT EXISTS claim(day TEXT PRIMARY KEY)")
        cur = db.execute("INSERT OR IGNORE INTO claim(day) VALUES (?)", (day,))
        return cur.rowcount == 1

def github(token, path, payload=None):
    req = Request(ROOT + path,
                  data=None if payload is None else json.dumps(payload).encode(),
                  headers={"Authorization": "Bearer " + token,
                           "Accept": "application/vnd.github+json",
                           "Content-Type": "application/json",
                           "X-GitHub-Api-Version": "2022-11-28"})
    with urlopen(req, timeout=12) as res:
        if payload is not None:
            return res.status == 204
        return json.load(res)

def observe(now, sessions, dsn, token):
    import psycopg
    target = latest_published(now, sessions)
    if target is None:
        raise ValueError("PUBLICATION_UNVERIFIED")
    day = local(now).date().isoformat()
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        conn.execute("SET LOCAL statement_timeout = '5s'")
        row = conn.execute("SELECT stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s",
                           (target.strftime("%Y%m%d"),)).fetchone()
        slots = conn.execute("SELECT slot FROM nova_krx_daily_v1.run WHERE slot LIKE %s",
                             (day + "-%",)).fetchall()
    if row is not None and (type(row[0]) is not int or row[0] <= 0):
        raise ValueError("ARCHIVE_UNVERIFIED")
    workflow = github(token, WORKFLOW)
    if workflow.get("state") != "active":
        raise ValueError("WORKFLOW_UNAVAILABLE")
    start = local(now).replace(hour=0, minute=0, second=0, microsecond=0)
    query = urlencode({"created": ">=" + start.isoformat(), "per_page": 100})
    result = github(token, WORKFLOW + "/runs?" + query)
    runs = result.get("workflow_runs")
    if not isinstance(runs, list) or type(result.get("total_count")) is not int or result["total_count"] != len(runs) or len(runs) >= 100:
        raise ValueError("RUN_LIST_INCOMPLETE")
    # Old queued/running jobs can also conflict with today's dispatch.
    for status in ACTIVE:
        pending = github(token, WORKFLOW + "/runs?" + urlencode({"status": status, "per_page": 1}))
        if type(pending.get("total_count")) is not int:
            raise ValueError("RUN_LIST_INCOMPLETE")
        if pending["total_count"] > 0:
            runs.append({"status": status, "event": "schedule"})
    return decision(now, sessions, 0 if row is None else row[0], slots, runs)

def run(*, dispatch=False, env=None, clock=None, session_reader=None,
        observer=observe, claimant=claim, sender=github):
    env = os.environ if env is None else env
    clock = clock or (lambda: datetime.now(KST))
    def result(state, requested=False):
        return {"state": state, "dispatch_requested": requested,
                "collection_verified": False, "provider_calls": 0,
                "orders_enabled": False, "claim_release": False}
    try:
        now = local(clock())
        if not time(8,30) <= now.time() < time(8,40):
            return result("OUTSIDE_RECOVERY_WINDOW")
        if session_reader is None:
            from nova_atr_reviewed_calendar import reviewed_sessions
            session_reader = reviewed_sessions
        sessions = session_reader(now.date()-timedelta(days=14), now.date())
        if now.date() not in sessions:
            return result("NON_SESSION")
        token = env.get("NOVA_KRX_WATCHDOG_ACTIONS_TOKEN")
        dsn = env.get("NOVA_KRX_WATCHDOG_READ_DSN")
        if not token or not dsn:
            return result("CREDENTIALS_NOT_READY")
        state = observer(now, sessions, dsn, token)
        if state != "ELIGIBLE_DISPATCH_ONLY":
            return result(state)
        if not dispatch or env.get("NOVA_KRX_WATCHDOG_ENABLED") != "1":
            return result("DRY_RUN_ELIGIBLE")
        path = env.get("NOVA_KRX_WATCHDOG_CLAIM_PATH")
        if not path or not os.path.isabs(path) or not os.path.isdir(os.path.dirname(path)):
            return result("PERSISTENT_CLAIM_PATH_REQUIRED")
        if not claimant(path, now.date().isoformat()):
            return result("LOCAL_CLAIM_EXISTS")
        # Recheck after claim: never dispatch based on a stale observation.
        fresh = local(clock())
        if fresh.date() != now.date() or not time(8,30) <= fresh.time() < time(8,40):
            return result("CLAIMED_WINDOW_CLOSED")
        state = observer(fresh, sessions, dsn, token)
        if state != "ELIGIBLE_DISPATCH_ONLY":
            return result("CLAIMED_" + state)
        fresh = local(clock())
        if fresh.date() != now.date() or not time(8,30) <= fresh.time() < time(8,40):
            return result("CLAIMED_WINDOW_CLOSED")
    except Exception:
        return result("READ_OR_CLAIM_UNCONFIRMED")
    try:
        ok = sender(token, WORKFLOW + "/dispatches", {"ref": "main"})
        return result("DISPATCH_ACCEPTED" if ok is True else "DISPATCH_UNCONFIRMED", True)
    except Exception:
        return result("DISPATCH_UNCONFIRMED", True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dispatch", action="store_true")
    q = run(dispatch=parser.parse_args().dispatch)
    print(json.dumps(q, allow_nan=False))
