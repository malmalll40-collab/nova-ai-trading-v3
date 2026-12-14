"""Opt-in scheduled forward observation; no orders or live scoring.
A missing or late publication is never retried after the open.
"""
import json,os
from datetime import datetime,time
from krx_publication import KST,local
import nova_breadth_forward_snapshot as snap
import nova_breadth_dedicated_store as store
import nova_breadth_forward_evidence as evidence

def run(source_dsn,writer_dsn,*,now,enabled=False):
    if enabled is not True:return dict(state='DISABLED',db_write=False,orders_enabled=False)
    now=local(now)
    try:asof,opened=snap.schedule(now)
    except ValueError as exc:
        if str(exc) in ('OUTSIDE_ENTRY_WINDOW','NOT_PUBLISHED','ENTRY_ALREADY_OPEN'):
            return dict(state=str(exc),db_write=False,orders_enabled=False)
        raise
    if not source_dsn or not writer_dsn:raise ValueError('NOT_CONFIGURED')
    store.options(writer_dsn)
    import psycopg
    with psycopg.connect(writer_dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION READ ONLY')
        store.scope(c)
        previous=c.execute(f'SELECT digest FROM {store.TABLE} WHERE entry_day=%s',(opened.date(),)).fetchone()
        if previous:return dict(state='ALREADY_STORED_NO_RETRY',entry_day=opened.date().isoformat(),digest=previous[0],db_write=False,orders_enabled=False)
    return store.collect(source_dsn,writer_dsn,now=now)

def recovery_due(now):
    # Recheck after queue and dependency installation. The collector independently
    # checks the exchange calendar, publication and transaction clock.
    return time(8,41) <= local(now).time() < time(8,55)

def main():
    try:
        now=datetime.now(KST)
        if os.getenv('NOVA_BREADTH_RECOVERY')=='1' and not recovery_due(now):
            print(json.dumps(dict(state='OUTSIDE_RECOVERY_WINDOW',db_write=False,orders_enabled=False)))
            return
        q=run(os.getenv('NOVA_VOLUME_RESEARCH_DSN'),os.getenv('NOVA_BREADTH_WRITER_DSN'),
              now=now,enabled=os.getenv('NOVA_BREADTH_FORWARD_ENABLED')=='1')
        print(json.dumps(q,allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(state='FORWARD_OBSERVATION_BLOCKED_OR_UNCERTAIN',error_type=type(exc).__name__,signal_authorized=False,orders_enabled=False)))
        raise SystemExit(1) from None
if __name__=='__main__':main()
