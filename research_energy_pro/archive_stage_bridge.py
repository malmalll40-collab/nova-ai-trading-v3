"""Copy one verified official archive into historical stage, never call a provider.
The source is the existing MAX read-only checkpoint; destination is the existing
append-only stage writer. No prospective receipts, orders, schema grants or retry.
"""
import json,hashlib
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

def append(db,day,prepared,Jsonb):
    """Single atomic transaction, same day lock as historical collector.
    Only unclaimed dates; any preexisting claim or conflicting snapshot stops.
    No retrospective draft or prospective receipt is created.
    """
    iso=datetime.strptime(day,'%Y%m%d').date().isoformat()
    stocks,indices,digest=prepared
    with db() as c:
        if c.execute('SELECT current_database(),current_user').fetchone()!=('nova_research','nova_volume_stage_writer'):
            raise ValueError('TARGET_IDENTITY')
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
