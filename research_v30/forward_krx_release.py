"""Research staging only. Caller supplies independently verified next open.
No scheduler installation, receipt, signal, or trading authorization here.
"""
from contextlib import closing
from datetime import datetime, timedelta
import sqlite3
from research_v30.forward_krx_daily import KST, PublicationPending

OFFSETS=(50,35,20)
WINDOW=5
CUTOFF=10

def run_slot(db_path,day,next_open,stage,*,calendar_verified=False,clock=None):
    if not calendar_verified:
        return 'CALENDAR_UNVERIFIED'
    if clock is None: clock=lambda: datetime.now(KST)
    signal_day=datetime.strptime(day,'%Y%m%d').date()
    if next_open.tzinfo is None or next_open.utcoffset() is None:
        raise ValueError('timezone-aware open required')
    opening=next_open.astimezone(KST)
    now=clock().astimezone(KST)
    if not signal_day<opening.date() or opening.date()!=now.date():
        return 'OUTSIDE_VERIFIED_SESSION'
    deadline=opening-timedelta(minutes=CUTOFF)
    if now>=deadline: return 'DEADLINE_MISSED'
    slot=next((i for i,m in enumerate(OFFSETS) if opening-timedelta(minutes=m)<=now<opening-timedelta(minutes=m-WINDOW)),None)
    if slot is None: return 'WAIT_SLOT'
    with closing(sqlite3.connect(db_path,timeout=5)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS release_attempt (day TEXT, slot INTEGER, opening TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(day,slot))')
        db.execute('BEGIN IMMEDIATE')
        rows=db.execute('SELECT slot,opening,status FROM release_attempt WHERE day=? ORDER BY slot',(day,)).fetchall()
        if any(o!=opening.isoformat() for _,o,_ in rows):return 'CALENDAR_CHANGED'
        if any(s=='RUNNING' for _,_,s in rows):return 'UNCERTAIN_PRIOR_ATTEMPT'
        if any(s in ('STAGED','DEADLINE_MISSED','FAILED') for _,_,s in rows):return 'TERMINAL'
        if any(i>=slot for i,_,_ in rows):return 'ALREADY_ATTEMPTED'
        db.execute('INSERT INTO release_attempt VALUES (?,?,?,?)',(day,slot,opening.isoformat(),'RUNNING'))
        db.commit()
        try:
            # Never dispatch if acquiring the claim took us past the slot.
            if clock().astimezone(KST)>=opening-timedelta(minutes=OFFSETS[slot]-WINDOW):
                status='DEADLINE_MISSED'
            else:
                stage()
                status='STAGED' if clock().astimezone(KST)<deadline else 'DEADLINE_MISSED'
        except PublicationPending:
            status='WAIT_PUBLICATION' if slot<len(OFFSETS)-1 and clock().astimezone(KST)<deadline else 'DEADLINE_MISSED'
        except Exception:
            # No retry for auth, transport, schema, inventory or storage errors.
            status='FAILED'
        with db:
            n=db.execute("UPDATE release_attempt SET status=? WHERE day=? AND slot=? AND status='RUNNING'",(status,day,slot)).rowcount
            if n!=1:raise RuntimeError('claim lost')
        return status
