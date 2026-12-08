"""Bounded append-only forward evidence store, explicit invocation only.
Separate restricted writer DSN; never alters source collector permissions.
No live signal or orders. No historical/backdated observation.
"""
from datetime import datetime
from krx_publication import KST,local
import nova_breadth_forward_evidence as evidence

TABLE='nova_breadth_forward_v1.evidence'
ROLE='nova_breadth_writer'
LOCK=601576231
CAP=60
GUARD=350*1024*1024
HEADROOM=16*1024*1024

def require(ok,code):
    if not ok:raise ValueError(code)

def options(dsn):
    from psycopg.conninfo import conninfo_to_dict
    p=conninfo_to_dict(dsn)
    require(p.get('dbname')=='nova_research' and p.get('user')==ROLE
        and p.get('host','').endswith('.neon.tech') and ',' not in p['host']
        and p.get('sslmode') in ('require','verify-ca','verify-full')
        and not any(p.get(k) for k in ('hostaddr','service','options')),'WRITER_DSN_SCOPE')

def scope(c):
    c.execute("SET LOCAL statement_timeout='5s'")
    c.execute("SET LOCAL lock_timeout='3s'")
    require(c.execute('SELECT current_database(),current_user').fetchone()==('nova_research',ROLE),'WRITER_IDENTITY')
    require(c.execute('SELECT to_regclass(%s)',(TABLE,)).fetchone()[0] is not None,'STORE_NOT_PROVISIONED')
    require(c.execute("SELECT NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls OR rolinherit) AND NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE member=pg_roles.oid) FROM pg_roles WHERE rolname=current_user").fetchone()==(True,),'WRITER_ROLE')
    require(c.execute("SELECT has_table_privilege(current_user,%s,'SELECT'),has_table_privilege(current_user,%s,'UPDATE,DELETE,TRUNCATE,TRIGGER'),has_schema_privilege(current_user,'nova_breadth_forward_v1','CREATE'),has_column_privilege(current_user,%s,'stored_at','INSERT')",(TABLE,TABLE,TABLE)).fetchone()==(True,False,False,False),'WRITER_PRIVILEGES')

def _persist(dsn,packed,digest):
    import psycopg
    q=evidence.verify(packed,digest)
    require(q['state']=='EVIDENCE_REPLAY_OK','REPLAY')
    obj=evidence.unpack(packed,digest);d=obj['decision']
    prepared=local(datetime.fromisoformat(d['prepared_at']))
    opened=local(datetime.fromisoformat(d['entry_open']))
    require(d['entry_day']==opened.date().isoformat() and prepared<opened,'ENTRY_SCOPE')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        scope(c)
        require(c.execute('SELECT pg_try_advisory_xact_lock(%s)',(LOCK,)).fetchone()==(True,),'STORE_BUSY')
        clock=c.execute('SELECT clock_timestamp()').fetchone()[0]
        require(prepared<=clock<opened and (clock-prepared).total_seconds()<=120,'CLOCK_OR_LATE')
        require(c.execute('SELECT pg_database_size(current_database())').fetchone()[0]+len(packed)+HEADROOM<=GUARD,'STORAGE_GUARD')
        require(c.execute(f'SELECT count(*) FROM {TABLE}').fetchone()[0]<CAP,'PILOT_CAP')
        inserted=c.execute(f'INSERT INTO {TABLE}(entry_day,prepared_at,entry_open,digest,packed) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING stored_at',(opened.date(),prepared,opened,digest,packed)).fetchone()
        require(inserted is not None,'IMMUTABLE_DAY_EXISTS')
        require(prepared<=inserted[0]<opened and (inserted[0]-prepared).total_seconds()<=120,'LATE_INSERT')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        scope(c)
        got=c.execute(f'SELECT prepared_at,entry_open,digest,packed,stored_at FROM {TABLE} WHERE entry_day=%s',(opened.date(),)).fetchone()
        require(got is not None and got[:3]==(prepared,opened,digest) and bytes(got[3])==packed and got[4]==inserted[0],'READBACK_MISMATCH')
    return dict(state='FORWARD_EVIDENCE_READBACK_OK',entry_day=d['entry_day'],digest=digest,
                stored_at=local(got[4]).isoformat(),packed_bytes=len(packed),
                prospective_qualified=False,signal_authorized=False,orders_enabled=False)

def collect(source_dsn,writer_dsn,*,now):
    options(writer_dsn)
    packed,q=evidence.build(source_dsn,now=now)
    require(q.get('source_archive_rechecked') is True,'SOURCE_NOT_CHECKED')
    return dict(_persist(writer_dsn,packed,q['digest']),source_archive_rechecked=True)
