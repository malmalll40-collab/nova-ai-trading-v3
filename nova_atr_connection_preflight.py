"""Read-only ATR connection and archive preflight. No provider calls or writes."""
from datetime import date
import nova_atr_history_restore as h
import nova_atr_forward_contract as f
from krx_publication import local,latest_published
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_atr_forward_source import BASE,FIRST
from nova_atr_forward_store import TABLE

def archive_scope(now,sessions,rows):
    now=local(now);published=latest_published(now,sessions)
    expected=[d.strftime('%Y%m%d') for d in sessions if BASE<d and published is not None and d<=published]
    found=[r[0] for r in rows]
    if len(found)!=len(set(found)):raise ValueError('DUPLICATE_DAY')
    invalid=[]
    for day,hsh,n,meta,stored in rows:
        if len(hsh)!=64 or any(c not in '0123456789abcdef' for c in hsh) or type(n) is not int or n<=0 or not isinstance(meta,dict) or meta.get('day')!=day or meta.get('source')!='KRX_OFFICIAL' or meta.get('complete') is not True or set(meta.get('market_counts',{}))!={'KOSPI','KOSDAQ'} or sum(meta['market_counts'].values())!=n or stored is None or local(stored)>now:invalid.append(day)
    missing=sorted(set(expected)-set(found))
    unexpected=sorted(set(found)-{d.strftime('%Y%m%d') for d in sessions if BASE<d<now.date()})
    return dict(latest_published=published.isoformat() if published else None,latest_stored=max(found,default=None),expected_sessions=len(expected),stored_sessions=len(set(expected)&set(found)),missing_days=missing,unexpected_days=unexpected,invalid_days=invalid,source_metadata_ready=bool(expected) and not(missing or unexpected or invalid),first_anchor_reached=bool(published and published>=f.FIRST_ANCHOR))

def run(source_dsn,writer_dsn):
    import psycopg
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='15s'")
        m=h.checked_manifest(db)
        now=local(db.execute('SELECT clock_timestamp()').fetchone()[0])
        sessions=list(reviewed_sessions(FIRST,now.date()))
        rows=db.execute('SELECT day,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily ORDER BY day LIMIT 151').fetchall()
        if len(rows)>150:raise ValueError('PILOT_CAP')
        scope=archive_scope(now,sessions,rows)
        meta=db.execute('SELECT name,rows,raw_sha,octet_length(body) FROM nova_energy_pro_archive_read.chunk').fetchall()
        expected={x['file']:(x['rows'],x['raw_sha256'],x['compressed_bytes']) for x in m['chunks']}
        if len(meta)!=len(expected) or {n:(r,d,b) for n,r,d,b in meta}!=expected:raise ValueError('CHUNK_METADATA')
    with psycopg.connect(writer_dsn,connect_timeout=5) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ ONLY')
        db.execute("SET LOCAL statement_timeout='10s'")
        if db.execute('SELECT current_database(),current_user').fetchone()!=('nova_research','nova_atr_writer'):raise ValueError('WRITER_IDENTITY')
        row=db.execute("""SELECT has_table_privilege(current_user,%s,'SELECT'),
            has_table_privilege(current_user,%s,'UPDATE,DELETE,TRUNCATE'),
            has_schema_privilege(current_user,'nova_atr_forward_v1','CREATE'),
            has_column_privilege(current_user,%s,'stored_at','INSERT'),
            has_column_privilege(current_user,%s,'entry_day','INSERT'),
            has_column_privilege(current_user,%s,'prepared_at','INSERT'),
            has_column_privilege(current_user,%s,'entry_open','INSERT'),
            has_column_privilege(current_user,%s,'digest','INSERT'),
            has_column_privilege(current_user,%s,'packed','INSERT')""",(TABLE,)*8).fetchone()
        if row!=(True,False,False,False,True,True,True,True,True):raise ValueError('WRITER_PRIVILEGES')
        n=db.execute(f'SELECT count(*) FROM {TABLE}').fetchone()[0]
        size=db.execute('SELECT pg_database_size(current_database())').fetchone()[0]
        if n>=120 or size+2097152+16777216>367001600:raise ValueError('STORE_CAP')
        writer_now=local(db.execute('SELECT clock_timestamp()').fetchone()[0])
        if abs((writer_now-now).total_seconds())>60:raise ValueError('CLOCK_SCOPE')
    return dict(state='ATR_CONNECTION_PREFLIGHT_METADATA_ONLY',manifest_sha256=h.a.MANIFEST_SHA,chunk_count=len(meta),verified_member_count=len(m['members']),archive_bytes_verified_this_run=False,source=scope,writer_batch_count=n,writer_database_bytes=size,source_role='nova_atr_source_reader',writer_role='nova_atr_writer',activation_authorized=False,independent_observation_verified=False,signal_authorized=False,orders_enabled=False,provider_calls=0)
