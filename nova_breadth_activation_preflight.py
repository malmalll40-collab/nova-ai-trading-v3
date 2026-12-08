"""Read-only activation check, never starts observation or sets credentials."""
from datetime import datetime
from krx_publication import KST
import nova_breadth_dedicated_store as store
import nova_breadth_verified_input as source
import nova_breadth_forward_evidence as evidence

def run(source_dsn,writer_dsn):
    import psycopg
    if not source_dsn or not writer_dsn:raise ValueError('NOT_CONFIGURED')
    source.options(source_dsn);store.options(writer_dsn)
    ident=evidence.identity()
    with psycopg.connect(source_dsn,connect_timeout=5) as c:
        source.scope(c,'nova_research')
        latest=c.execute('SELECT max(day) FROM nova_volume_stage.snapshot').fetchone()[0]
        if latest is None:raise ValueError('STAGE_EMPTY')
    with psycopg.connect(writer_dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION READ ONLY')
        store.scope(c)
        if c.execute("SELECT has_column_privilege(current_user,%s,'packed','INSERT')",(store.TABLE,)).fetchone()!=(True,):
            raise ValueError('INSERT_DENIED')
        count=c.execute(f'SELECT count(*) FROM {store.TABLE}').fetchone()[0]
        size=c.execute('SELECT pg_database_size(current_database())').fetchone()[0]
        if count>=store.CAP or size+store.HEADROOM+evidence.MAX_PACKED>store.GUARD:
            raise ValueError('CAP_OR_STORAGE')
    return dict(state='ACTIVATION_PREFLIGHT_OK',checked_at=datetime.now(KST).isoformat(),
                latest_stage=latest.isoformat(),evidence_rows=count,db_bytes=size,
                frozen_policy_verified=True,identity_sha256=ident['policy']['identity_sha256'],
                writer_permissions_verified=True,db_write=False,provider_calls=0,
                prospective_qualified=False,signal_authorized=False,orders_enabled=False)

SAFE_CODES=frozenset(('NOT_CONFIGURED','DSN_SCOPE','WRITER_DSN_SCOPE','IDENTITY','STAGE_EMPTY',
    'WRITER_IDENTITY','STORE_NOT_PROVISIONED','WRITER_ROLE','WRITER_PRIVILEGES',
    'INSERT_DENIED','CAP_OR_STORAGE','FROZEN_PYTHON_MISMATCH'))
def safe_error(exc):
    # Never print arbitrary exception text, connection strings or passwords.
    code=str(exc) if isinstance(exc,ValueError) else ''
    return dict(state='ACTIVATION_PREFLIGHT_BLOCKED',
                error_type=type(exc).__name__,reason=code if code in SAFE_CODES else 'DETAIL_WITHHELD',
                db_write=False,orders_enabled=False)

if __name__=='__main__':
    import json,os
    try:print(json.dumps(run(os.getenv('NOVA_VOLUME_RESEARCH_DSN'),os.getenv('NOVA_BREADTH_WRITER_DSN')),allow_nan=False))
    except Exception as exc:
        print(json.dumps(safe_error(exc)))
        raise SystemExit(1) from None
