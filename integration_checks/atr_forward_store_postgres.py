"""Disposable PostgreSQL test; never connects to production."""
from pathlib import Path
from datetime import datetime,timedelta
import psycopg
from krx_publication import KST
import nova_atr_forward_store as s
import nova_atr_forward_contract as f
ADMIN='postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research'
WRITER='postgresql://nova_atr_writer:local_ci_atr_only@127.0.0.1:5432/nova_research'
def main():
    with psycopg.connect(ADMIN,autocommit=True) as db:
        db.execute("CREATE ROLE nova_atr_writer LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'local_ci_atr_only'")
        db.execute(Path('research_atr_forward_store_v1.sql').read_text())
    now=datetime.now(KST);op=now+timedelta(minutes=5)
    # CI clock can precede the prospective start; simulate the policy cutoff only.
    from unittest.mock import patch
    from datetime import date
    day=(now.date()-timedelta(days=1)).isoformat();days=[[day.replace('-',''),'a'*64]]
    q=dict(eligible_history_count=0,panel_count=400,unverified_or_insufficient_count=400,complete_panel_review=False,asof=day,policy_sha256=f.POLICY_SHA,signal_authorized=False,orders_enabled=False,rows=[])
    report=dict(state='ATR_PREPARED_RESEARCH_ONLY',policy_sha256=f.POLICY_SHA,prepared_at=now.isoformat(),entry_open=op.isoformat(),entry_day=op.date().isoformat(),asof=day,archive_sha256=f.digest(dict(history=f.STOCK_SHA,days=days)),source_days=days,reports={m:dict(q) for m in f.PANEL_SHA},signal_authorized=False,orders_enabled=False,independent_observation_verified=False)
    # Avoid crossing midnight in the synthetic observation window.
    if op.date()!=now.date():op=now+timedelta(seconds=2);report['entry_open']=op.isoformat();report['entry_day']=op.date().isoformat()
    with patch.object(f,'FIRST_ANCHOR',date(2000,1,1)):
        try:s.persist(ADMIN,report)
        except ValueError as e:assert str(e)=='WRITER_IDENTITY'
        else:raise AssertionError('admin accepted')
        assert s.persist(WRITER,report)['state']=='ATR_EVIDENCE_READBACK_OK'
        try:s.persist(WRITER,report)
        except ValueError as e:assert str(e)=='IMMUTABLE_DAY_EXISTS'
        else:raise AssertionError('duplicate accepted')
    for stmt in [f'DELETE FROM {s.TABLE}',f'UPDATE {s.TABLE} SET digest=digest',f'TRUNCATE {s.TABLE}', 'CREATE TABLE nova_atr_forward_v1.unauthorized(id int)',f'INSERT INTO {s.TABLE}(stored_at) VALUES(now())']:
        try:
            with psycopg.connect(WRITER) as db:db.execute(stmt)
        except psycopg.errors.InsufficientPrivilege:pass
        else:raise AssertionError('unexpected permission')
    print('ATR_FORWARD_STORE_POSTGRES_PASS: restricted role, database clock, immutable day, independent readback, no mutation or timestamp override')
if __name__=='__main__':main()
