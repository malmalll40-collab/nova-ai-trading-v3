"""Read-only, bounded KRX/KIS inputs for offline three-source research.
Reuse existing digest/identity/conflict checks. Legacy KIS archives do not
retain independent cross-endpoint scope proof. KRX archive integrity likewise
cannot establish regular-only session coverage. Never promote either.
"""
from datetime import date
import math
import re

from nova_hybrid_archive_preview import history_rows, regular_rows, RAW_LIMIT
from nova_kiwoom_regular_crosscheck import FIELDS, SCOPE, _bar
from forward_shadow.daily_archive import publication_scope

def _normalized(ohlcv):
    values={}
    for field in FIELDS:
        v=ohlcv[field.capitalize()]
        if type(v) not in (int,float) or not math.isfinite(v) or v!=int(v):
            raise ValueError('NONINTEGER_BAR')
        values[field]=int(v)
    return _bar(values)

def read_pair(cur,*,symbol,session_date,now):
    if not isinstance(symbol,str) or not re.fullmatch(r'[0-9]{6}[.]K[SQ]',symbol) or type(session_date) is not date:
        raise ValueError('REQUEST')
    day=session_date.strftime('%Y%m%d')
    if day not in publication_scope(now)[1]:
        raise ValueError('UNPUBLISHED_SESSION')
    label=session_date.isoformat()
    report=dict(state='ARCHIVE_INPUT_PENDING',research_only=True,provider_calls=0,
                db_write=False,live_promotion_authorized=False,orders_enabled=False,
                symbol=symbol,day=label)
    cur.execute("SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000",(day,))
    row=cur.fetchone()
    if row is None:return {},dict(report,state='KRX_MISSING')
    rows=history_rows(row,day,{symbol})
    if symbol not in rows:return {},dict(report,state='KRX_SYMBOL_MISSING')
    krx=_normalized(rows[symbol])
    base=dict(symbol=symbol[:6],session_date=label,completed=True)
    records={'KRX':dict(base,source='KRX',scope='KRX_PUBLISHED_DAILY_RAW',scope_verified=False,archive_integrity_verified=True,**krx)}
    cur.execute("""SELECT id,lookup_key,payload FROM public.nova_kis_regular_v542
        WHERE payload::jsonb->>'day'=%s AND payload::jsonb->>'symbol'=%s
        ORDER BY id LIMIT %s""",(label,symbol,RAW_LIMIT+1))
    raw=cur.fetchall()
    observations,conflicts=regular_rows(raw,label)
    if symbol in conflicts:return records,dict(report,state='KIS_CONFLICT',kis_observations=len(raw))
    if symbol not in observations:return records,dict(report,state='KIS_MISSING',kis_observations=len(raw))
    kis=_normalized(observations[symbol]['ohlcv'])
    records['KIS']=dict(base,source='KIS',scope=SCOPE,scope_verified=False,archive_integrity_verified=True,**kis)
    fields=[k for k in FIELDS if krx[k]!=kis[k]]
    return records,dict(report,state='PAIR_RESEARCH_ONLY',kis_observations=len(raw),
                        pair_values_match=not fields,mismatch_fields=fields,
                        krx_regular_scope_verified=False,kis_independent_scope_verified=False)

def run(dsn,*,symbol,session_date,now):
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as db,db.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        cur.execute("SET LOCAL statement_timeout='5s'")
        return read_pair(cur,symbol=symbol,session_date=session_date,now=now)
