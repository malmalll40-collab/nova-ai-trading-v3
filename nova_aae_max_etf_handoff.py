"""Bounded MAX ETF handoff. Default read-only; explicit operator apply only.
No provider calls, grants, new secrets, model execution, activation or orders.
"""
import argparse,json,os
from forward_shadow import etf_daily as e
from nova_aae_max_etf_prefix import verify as verify_proxy
from nova_aae_max_stock_append import DAYS

SRC='nova_aae_etf_daily_v1.daily'
DST='nova_max_checkpoint_v1.etf_input'
COLS='day,body,digest,rows,prior_count,summary,stored_at'
PILOT=('STORED',DAYS[0],None)
def canonical(row):
    e.require(len(row)==7 and row[6] is not None and row[6].utcoffset() is not None,'ETF timestamp')
    return (row[0],bytes(row[1]),*row[2:])

def plan(pilot,source,destination,stock_days):
    a=[canonical(r) for r in source];b=[canonical(r) for r in destination]
    days=[r[0] for r in a];existing=[r[0] for r in b]
    e.require(days==list(DAYS[:len(days)]) and existing==days[:len(existing)],'ETF prefix')
    e.require(a[:len(b)]==b,'ETF destination conflict')
    if not a:
        e.require(not b,'ETF destination without source')
        return [],dict(state='WAIT_FOR_PILOT' if pilot is None else 'PILOT_NOT_CONFIRMED',verified_days=[],existing_days=[],pending_days=[],orders_enabled=False)
    e.require(pilot==PILOT,'ETF pilot not confirmed')
    prior=e.BASE_COUNT
    for row in a:
        day,packed,digest,n,count,summary,stored=row
        e.require(day in stock_days and count==prior,'ETF stock coverage or prior chain')
        e.require(e.verify(packed,digest,day,count)==summary,'ETF full source verification')
        q=verify_proxy(row[:6],day)
        e.require(q['rows']==n,'ETF proxy count')
        prior=n
    missing=a[len(b):]
    return missing,dict(state='VERIFIED_PENDING_COPY' if missing else 'VERIFIED_ALREADY_LINKED',
        verified_days=days,existing_days=existing,pending_days=[r[0] for r in missing],
        source_timestamp_preserved=True,orders_enabled=False)

def run(dsn,apply=False):
    import psycopg
    from psycopg.types.json import Jsonb
    with psycopg.connect(dsn,connect_timeout=8) as db,db.cursor() as cur:
        if not apply:cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute("SET LOCAL statement_timeout='20s'")
        cur.execute("SET LOCAL lock_timeout='3s'")
        cur.execute('SELECT current_database()')
        e.require(cur.fetchone()==('neondb',),'database identity')
        if apply:
            e.require(e.stock.collection_clear(cur),'collection busy')
            cur.execute(f'LOCK TABLE {SRC} IN SHARE MODE')
            cur.execute(f'LOCK TABLE {DST} IN SHARE ROW EXCLUSIVE MODE')
        cur.execute(f"SELECT state,target_day,error FROM {e.NS}.attempt WHERE session_day='20261207'")
        pilot=cur.fetchone()
        cur.execute(f'SELECT {COLS} FROM {SRC} WHERE day=ANY(%s) ORDER BY day',(list(DAYS),))
        source=cur.fetchall()
        cur.execute(f'SELECT {COLS} FROM {DST} ORDER BY day')
        dest=cur.fetchall()
        cur.execute("""SELECT a.day FROM nova_krx_daily_v1.daily a
            JOIN nova_max_checkpoint_v1.stock_input b ON a.day=b.day
            WHERE a.day=ANY(%s) AND a.digest=b.digest AND a.stock_rows=b.stock_rows
            AND a.summary=b.summary GROUP BY a.day HAVING count(*)=1""",(list(DAYS),))
        stock_days={r[0] for r in cur.fetchall()}
        pending,report=plan(pilot,source,dest,stock_days)
        if apply and pending:
            e.stock.budget(cur,2*sum(len(r[1]) for r in pending)+65536)
            for r in pending:
                cur.execute(f'INSERT INTO {DST} ({COLS}) VALUES (%s,%s,%s,%s,%s,%s,%s)',(*r[:5],Jsonb(r[5]),r[6]))
                e.require(cur.rowcount==1,'ETF insert')
            cur.execute(f'SELECT {COLS} FROM {DST} ORDER BY day')
            remainder,checked=plan(pilot,source,cur.fetchall(),stock_days)
            e.require(not remainder,'ETF transfer readback')
            report.update(state='LINKED',linked_days=[r[0] for r in pending],pending_days=[])
        report.update(apply_requested=apply,provider_calls=0,model_executed=False,activation_authorized=False)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');a=p.parse_args()
    try:print(json.dumps(run(os.environ['NOVA_MAX_TRANSFER_DSN'],a.apply),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(state='HANDOFF_BLOCKED',error_type=type(exc).__name__,orders_enabled=False)))
        raise SystemExit(1) from None
