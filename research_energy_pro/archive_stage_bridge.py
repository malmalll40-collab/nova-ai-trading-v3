"""Copy one verified official archive into historical stage, never call a provider.
The source is the existing MAX read-only checkpoint; destination is the existing
append-only stage writer. No prospective receipts, orders, schema grants or retry.
"""
from datetime import datetime
from forward_shadow.daily_archive import verify as verify_bundle, publication_scope
from forward_shadow.collector import canonical as archive_canonical,convert
from research_v30.volume_daily_stage import collect,verify
from research_v30.forward_krx_daily import MARKETS

def prepare(record,day,now):
    if day not in publication_scope(now)[1]:raise ValueError('NOT_PUBLISHED')
    body,digest,n,summary=record
    if summary.get('source')!='KRX_OFFICIAL' or summary.get('complete') is not True or summary.get('day')!=day:
        raise ValueError('SOURCE_METADATA')
    counts=summary.get('market_counts',{})
    if set(counts)!=set(MARKETS) or sum(counts.values())!=n:
        raise ValueError('SOURCE_COUNTS')
    payload=verify_bundle(bytes(body),digest,day)
    _,checked=convert({k:archive_canonical(v) for k,v in payload.items()},day,counts)
    if any(checked[k]!=summary.get(k) for k in ('sha256','response_sha256','market_counts','index_close')):
        raise ValueError('SOURCE_READBACK')
    def archived(endpoint,d,key):
        if d!=day or key is not None:raise ValueError('ARCHIVE_ONLY')
        return payload[endpoint.split('/')[-1]]['OutBlock_1']
    stocks,indices,stage_digest=collect(day,None,request=archived)
    if len(stocks)!=n:raise ValueError('STAGE_COUNT')
    return stocks,indices,stage_digest

def writer_identity(c):
    # The deployed collector login has membership in the NOLOGIN writer group.
    identity=c.execute('SELECT current_database(),current_user,session_user').fetchone()
    if identity==('nova_research','nova_volume_collector','nova_volume_collector'):
        c.execute('SET LOCAL ROLE nova_volume_stage_writer')
    if c.execute('SELECT current_database(),current_user').fetchone()!=('nova_research','nova_volume_stage_writer'):
        raise ValueError('TARGET_IDENTITY')

def append(db,day,prepared,Jsonb):
    """Single atomic transaction, same day lock as historical collector.
    Only unclaimed dates; any preexisting claim or conflicting snapshot stops.
    No retrospective draft or prospective receipt is created.
    """
    iso=datetime.strptime(day,'%Y%m%d').date().isoformat()
    stocks,indices,digest=prepared
    with db() as c:
        writer_identity(c)
        c.execute("SET LOCAL statement_timeout='60s'")
        c.execute("SET LOCAL lock_timeout='3s'")
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",('nova-volume-window:'+iso,))
        old=c.execute('SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s',(iso,)).fetchone()
        if old:
            if old[0]!=digest:raise ValueError('IMMUTABLE_CONFLICT')
            return dict(state='EXISTING_READBACK_OK',**verify(c,iso,digest))
        claim=c.execute('INSERT INTO nova_volume_stage.collection_attempt(day) VALUES(%s) ON CONFLICT DO NOTHING RETURNING day',(iso,)).fetchone()
        if not claim:raise ValueError('PREEXISTING_CLAIM')
        c.execute('INSERT INTO nova_volume_stage.snapshot(day,digest) VALUES(%s,%s)',(iso,digest))
        with c.cursor() as cur:
            cur.executemany('INSERT INTO nova_volume_stage.stock(day,code,market,payload) VALUES(%s,%s,%s,%s)',[(iso,r['ISU_CD'],r['market'],Jsonb(r)) for r in stocks])
            cur.executemany('INSERT INTO nova_volume_stage.market_index(day,market,payload) VALUES(%s,%s,%s)',[(iso,r['market'],Jsonb(r)) for r in indices])
        result=verify(c,iso,digest)
    with db() as c:
        c.execute('SET TRANSACTION READ ONLY')
        writer_identity(c)
        c.execute("SET LOCAL statement_timeout='15s'")
        result=verify(c,iso,digest)
    return dict(state='ARCHIVE_STAGE_READBACK_OK',**result)

def sync(source_db,target_db,day,now,Jsonb,*,execute=False):
    # No implicit date selection or schedule. Read only unless explicitly enabled.
    if day not in publication_scope(now)[1]:raise ValueError('NOT_PUBLISHED')
    with source_db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        c.execute("SET LOCAL statement_timeout='10s'")
        if c.execute('SELECT current_database(),current_user').fetchone()!=('neondb','nova_max_research_reader'):
            raise ValueError('SOURCE_IDENTITY')
        r=c.execute('SELECT body,digest,stock_rows,summary FROM nova_max_checkpoint_v1.stock_input WHERE day=%s AND octet_length(body)<=2000000',(day,)).fetchone()
        if r is None:raise ValueError('SOURCE_UNAVAILABLE')
        prepared=prepare(r,day,now)
    result=append(target_db,day,prepared,Jsonb) if execute is True else dict(state='PREVIEW_ONLY',stock_rows=len(prepared[0]),index_rows=len(prepared[1]))
    return dict(result,day=day,source_sha256=r[1],provider_calls=0,historical_only=True,prospective_receipt=False,orders_enabled=False,inventory_verified=False)

def after_collection(source_dsn,report,now,admit,*,target_dsn=None):
    """One latest published day, reusing the authorized scheduled archive context.
    The source connection is the collector's existing DSN, read-only here.
    No new provider calls or schedules; failure cannot invalidate the archive.
    """
    import os
    base=dict(provider_calls=0,historical_only=True,prospective_receipt=False,orders_enabled=False)
    from nova_sre import stage_failure
    phase='PUBLICATION'
    try:
        if os.getenv('NOVA_ARCHIVE_STAGE_SYNC_ENABLED')!='1':
            return dict(base,state='DISABLED')
        _,eligible,_=publication_scope(now)
        # A completed collector slot must not prevent repairing a missed stage
        # handoff. Re-read official archive coverage before any target write.
        already_attempted=report.get('state')=='ALREADY_ATTEMPTED'
        complete=bool(eligible and report.get('state')=='COMPLETE' and report.get('latest_day')==eligible[-1] and report.get('missing_days')==[])
        if not eligible or not (complete or already_attempted):
            return dict(base,state='SKIPPED_INCOMPLETE_ARCHIVE')
        day=eligible[-1]
        if not admit():return dict(base,state='SKIPPED_BUSY')
        phase='CONFIGURATION'
        from psycopg import connect
        from psycopg.conninfo import conninfo_to_dict
        from psycopg.types.json import Jsonb
        target_dsn=os.getenv('NOVA_VOLUME_RESEARCH_DSN','') if target_dsn is None else target_dsn
        p=conninfo_to_dict(target_dsn)
        if p.get('dbname')!='nova_research' or p.get('user')!='nova_volume_collector' or not p.get('host','').endswith('.neon.tech') or ',' in p.get('host','') or p.get('hostaddr') or p.get('sslmode') not in ('require','verify-ca','verify-full') or p.get('options') or p.get('service'):
            return dict(base,state='TARGET_CONFIGURATION_BLOCKED',day=day)
        phase='SOURCE_READ'
        with connect(source_dsn,connect_timeout=5) as c:
            c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            c.execute("SET LOCAL statement_timeout='10s'")
            if c.execute('SELECT current_database()').fetchone()!=('neondb',):
                raise ValueError('SOURCE_IDENTITY')
            if already_attempted:
                # Exact eligible-day coverage from the same read-only snapshot.
                # Never reopen a provider claim or infer completeness from a slot.
                rows=c.execute('SELECT day FROM nova_krx_daily_v1.daily WHERE day=ANY(%s) ORDER BY day',(list(eligible),)).fetchall()
                if [r[0] for r in rows]!=list(eligible):
                    return dict(base,state='SKIPPED_INCOMPLETE_ARCHIVE',day=day)
            row=c.execute('SELECT body,digest,stock_rows,summary FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000',(day,)).fetchone()
            if row is None:raise ValueError('SOURCE_UNAVAILABLE')
            phase='SOURCE_VERIFY'
            prepared=prepare(row,day,now)
        if not admit():return dict(base,state='SKIPPED_BUSY',day=day)
        phase='TARGET_APPEND'
        result=append(lambda:connect(target_dsn,connect_timeout=5),day,prepared,Jsonb)
        return dict(base,day=day,**result)
    except Exception as exc:
        return dict(base,state='STAGE_SYNC_UNAVAILABLE',diagnostic=stage_failure(exc,phase))
