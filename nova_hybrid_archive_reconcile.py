"""Bounded, retrospective KIS regular OHLCV vs published KRX archive.
No provider call, persistence, training, inventory certification or order signal.
"""
import argparse,json,os
from datetime import datetime
from nova_hybrid_archive_preview import regular_rows,history_rows,LIMIT
from forward_shadow.daily_archive import publication_scope
from market_sessions import KST

def compare(day,observations,reference,conflicts=()):
    fields=('Open','High','Low','Close','Volume')
    rows=[]
    for symbol,o in sorted(observations.items()):
        k=reference.get(symbol)
        if not k or any(k.get(f,0)<=0 for f in fields):
            rows.append(dict(symbol=symbol,state='REFERENCE_UNAVAILABLE'));continue
        v=o['ohlcv']
        eq={f:v[f]==k[f] for f in fields}
        rows.append(dict(symbol=symbol,state='COMPARED',exact=eq,
                         volume_ratio=round(v['Volume']/k['Volume'],8)))
    compared=[r for r in rows if r['state']=='COMPARED']
    return dict(version='NOVA-HYBRID-RECONCILIATION-V1',day=day,
                observed=len(observations)+len(conflicts),compared=len(compared),
                exact_ohlc=sum(all(r['exact'][f] for f in fields[:4]) for r in compared),
                exact_volume=sum(r['exact']['Volume'] for r in compared),
                volume_lower=sum(r['volume_ratio']<1 for r in compared),
                conflicts=list(conflicts),rows=rows,inventory_verified=False,
                selection_authorized=False,activation_authorized=False,orders_enabled=False,
                provider_calls=0,db_write=False)

def preview(cur,day,now):
    if day not in publication_scope(now)[1]:raise ValueError('REFERENCE_NOT_ELIGIBLE')
    iso=datetime.strptime(day,'%Y%m%d').date().isoformat()
    cur.execute("SELECT id,lookup_key,payload FROM public.nova_kis_regular_v542 WHERE payload::jsonb->>'day'=%s ORDER BY id LIMIT %s",(iso,LIMIT+1))
    obs,conflicts=regular_rows(cur.fetchall(),iso)
    cur.execute("SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000",(day,))
    row=cur.fetchone()
    ref=history_rows(row,day,obs) if row else {}
    return dict(compare(iso,obs,ref,conflicts),reference_archive_verified=row is not None)

def run(dsn,day,now):
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as db,db.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        cur.execute("SET LOCAL statement_timeout='5s'")
        return preview(cur,day,now)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--day',required=True);a=p.parse_args()
    try:print(json.dumps(run(os.environ['DATABASE_URL'],a.day,datetime.now(KST)),allow_nan=False))
    except Exception as e:
        print(json.dumps(dict(state='BLOCKED_RESEARCH_ONLY',error_type=type(e).__name__,orders_enabled=False)))
        raise SystemExit(1) from None
