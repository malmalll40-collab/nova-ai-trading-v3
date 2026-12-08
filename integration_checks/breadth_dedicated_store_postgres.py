"""Disposable PostgreSQL least-privilege integration, no production writes."""
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import patch
import psycopg
import nova_breadth_dedicated_store as m

ADMIN='postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research'
WRITER='postgresql://nova_breadth_writer:local_ci_writer_only@127.0.0.1:5432/nova_research'

def reject(fn,reason):
    try:fn()
    except ValueError as exc:assert str(exc)==reason,(str(exc),reason)
    else:raise AssertionError('unexpected success')

def denied(sql,args=()):
    try:
        with psycopg.connect(WRITER) as c:c.execute(sql,args)
    except psycopg.errors.InsufficientPrivilege:return
    raise AssertionError('unexpected permission')

def main():
    # The prior snapshot integration creates the disposable research DB.
    with psycopg.connect(ADMIN,autocommit=True) as c:
        c.execute("CREATE ROLE nova_breadth_writer LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'local_ci_writer_only'")
        c.execute(Path('research_breadth_store_v1.sql').read_text())
    now=datetime.now(m.KST);opened=now+timedelta(minutes=10)
    packed=b'CI-only-fixture';digest='a'*64
    def save(dsn=WRITER,prepared=now,entry=opened):
        obj={'decision':dict(prepared_at=prepared.isoformat(),entry_open=entry.isoformat(),entry_day=entry.date().isoformat())}
        with patch.object(m.evidence,'verify',return_value={'state':'EVIDENCE_REPLAY_OK'}),patch.object(m.evidence,'unpack',return_value=obj):
            return m._persist(dsn,packed,digest)
    reject(lambda:save(ADMIN),'WRITER_IDENTITY')
    reject(lambda:save(prepared=now-timedelta(minutes=3)),'CLOCK_OR_LATE')
    reject(lambda:save(entry=now-timedelta(seconds=1),prepared=now-timedelta(seconds=2)),'CLOCK_OR_LATE')
    with psycopg.connect(ADMIN) as lock:
        lock.execute('SELECT pg_advisory_xact_lock(%s)',(m.LOCK,))
        reject(save,'STORE_BUSY')
    with patch.object(m,'GUARD',1):reject(save,'STORAGE_GUARD')
    q=save()
    assert q['state']=='FORWARD_EVIDENCE_READBACK_OK' and not q['prospective_qualified']
    reject(save,'IMMUTABLE_DAY_EXISTS')
    with patch.object(m,'CAP',1):reject(save,'PILOT_CAP')
    denied(f'UPDATE {m.TABLE} SET digest=%s',('b'*64,))
    denied(f'DELETE FROM {m.TABLE}')
    denied(f'TRUNCATE {m.TABLE}')
    denied('CREATE TABLE nova_breadth_forward_v1.unauthorized(id int)')
    denied(f'INSERT INTO {m.TABLE}(entry_day,prepared_at,entry_open,digest,packed,stored_at) VALUES(%s,%s,%s,%s,%s,%s)',(opened.date(),now,opened,digest,packed,now))
    with psycopg.connect(WRITER) as c:
        rows=c.execute(f'SELECT digest,packed,stored_at FROM {m.TABLE}').fetchall()
        assert len(rows)==1 and rows[0][0]==digest and bytes(rows[0][1])==packed
        assert now<=rows[0][2]<opened
    print('BREADTH_DEDICATED_STORE_POSTGRES_PASS: restricted writer, timestamp gates, immutable insert and readback, no update/delete/truncate/DDL/timestamp override; synthetic input only')
if __name__=='__main__':main()
