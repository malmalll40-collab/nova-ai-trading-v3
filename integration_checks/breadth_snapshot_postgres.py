"""Real disposable PostgreSQL check of the forward observation store.
Synthetic decision inputs only; never claims production forward evidence.
"""
from datetime import datetime,timedelta
from hashlib import sha256
from unittest.mock import patch
import json
import psycopg
import nova_breadth_forward_snapshot as m

ADMIN='postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_ci'
DB='postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research'

def rejects(fn,reason):
    try:fn()
    except ValueError as exc:assert str(exc)==reason,(str(exc),reason)
    else:raise AssertionError('Unexpected success: '+reason)

def main():
    with psycopg.connect(ADMIN,autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname='nova_research'").fetchone():
            c.execute('CREATE DATABASE nova_research')
    now=datetime.now(m.KST)
    # Exercise real DB clock and transaction boundaries with a synthetic
    # session opening 10 minutes after the CI clock, not an actual KRX day.
    opened=now+timedelta(minutes=10)
    def snapshot(prepared=now,entry=opened):
        return dict(version=m.VERSION,entry_day=entry.date().isoformat(),
                    entry_open=entry.isoformat(),prepared_at=prepared.isoformat(),
                    source_verified=False,signal_authorized=False,orders_enabled=False)
    def save(dsn=DB,prepared=now,entry=opened):
        with patch.object(m,'prepare',return_value=snapshot(prepared,entry)):
            return m.persist(dsn,{},[],now=prepared)
    rejects(lambda:save(ADMIN),'DB_SCOPE')
    rejects(lambda:save(prepared=now-timedelta(minutes=3)),'CLOCK_OR_LATE')
    rejects(lambda:save(prepared=now+timedelta(minutes=3)),'CLOCK_OR_LATE')
    rejects(lambda:save(entry=now-timedelta(seconds=1)),'CLOCK_OR_LATE')
    with psycopg.connect(DB) as lock:
        lock.execute('SELECT pg_advisory_xact_lock(%s)',(m.LOCK,))
        rejects(lambda:save(),'STORE_BUSY')
    with patch.object(m,'DB_GUARD',1):
        rejects(lambda:save(),'STORAGE_GUARD')
    with patch.object(m,'MAX_BYTES',1):
        rejects(lambda:save(),'BODY_LIMIT')
    with psycopg.connect(DB) as c:
        assert c.execute('SELECT to_regclass(%s)',(m.TABLE,)).fetchone()==(None,)
    result=save()
    assert result['state']=='SNAPSHOT_READBACK_OK'
    assert not result['source_verified'] and not result['prospective_qualified']
    assert not result['signal_authorized'] and not result['orders_enabled']
    rejects(lambda:save(),'IMMUTABLE_DAY_EXISTS')
    with patch.object(m,'MAX_SESSIONS',1):
        rejects(lambda:save(),'PILOT_CAP')
    with psycopg.connect(DB) as c:
        rows=c.execute(f'SELECT entry_day,digest,body,stored_at FROM {m.TABLE}').fetchall()
        assert len(rows)==1
        day,h,body,stored=rows[0]
        assert day==opened.date()
        assert h==result['digest']==sha256(bytes(body)).hexdigest()
        assert json.loads(bytes(body))==snapshot()
        assert now<=stored<opened
    print('BREADTH_SNAPSHOT_POSTGRES_PASS: real commit/readback, DB scope, timestamp bounds, lock, storage and body cap, immutable day, row cap; synthetic input only')
if __name__=='__main__':main()
