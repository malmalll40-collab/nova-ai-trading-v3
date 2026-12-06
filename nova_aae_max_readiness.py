"""NOVA MAX readiness only. No collection, model inference, scheduling, storage writes or activation."""
import argparse,json,os,re
from datetime import date,datetime
from zoneinfo import ZoneInfo
SHA='ab555875c21a97f2b4492781d8b34387375953c6d54fcc945c00f9299ff1b578'
MANIFEST='51120827f20a62225c987909e52741f3510a228c9e824e6b7b2278a427aa1107'
BASE='20261125'; SIZE=39234669

def require(ok,reason):
    if not ok:raise ValueError(reason)

def day(d):
    return isinstance(d,str) and re.fullmatch('[0-9]{8}',d) and date.fromisoformat(d).strftime('%Y%m%d')==d

def assess(expected,seed,stocks,etfs):
    require(expected==sorted(set(expected)) and all(day(d) and d>BASE for d in expected),'calendar')
    require(all(v==sorted(set(v)) and all(day(d) for d in v) for v in (stocks,etfs)),'stored dates')
    require(len(seed)<=1,'seed inventory')
    seed_ok=bool(seed and seed[0]==(SHA,MANIFEST,BASE,SIZE,SHA))
    missing_stock=[d for d in expected if d not in stocks]
    missing_etf=[d for d in expected if d not in etfs]
    common=BASE
    for d in expected:
        if d not in stocks or d not in etfs:break
        common=d
    blockers=['PRIVATE_RUNTIME_REPLAY_NOT_VERIFIED','LIVE_FEATURE_PARITY_NOT_VERIFIED','OFFICIAL_INVENTORY_NOT_VERIFIED','OFFICIAL_CALENDAR_AND_PUBLICATION_NOT_VERIFIED','EXTERNAL_TIMESTAMP_NOT_VERIFIED','ACTIVE_MANIFEST_NOT_FROZEN','MAX_RECEIPT_ADAPTER_NOT_VERIFIED']
    if not seed_ok:blockers.append('SEED_MISSING_OR_INVALID')
    if missing_stock:blockers.append('STOCK_GAPS')
    if missing_etf:blockers.append('ETF_GAPS')
    unexpected_stock=sorted(set(stocks)-set(expected))
    unexpected_etf=sorted(set(etfs)-set(expected))
    if unexpected_stock or unexpected_etf:blockers.append('UNEXPECTED_SOURCE_DATES')
    return dict(version='NOVA-MAX-V16.10-READINESS',state='BLOCKED_RESEARCH_ONLY',seed_hash_verified=seed_ok,
        seed_bytes=SIZE if seed_ok else 0,expected_sessions=len(expected),missing_stock=missing_stock,missing_etf=missing_etf,
        unexpected_stock=unexpected_stock,unexpected_etf=unexpected_etf,common_metadata_day=common,
        blockers=blockers,source_payloads_verified=False,inventory_verified=False,calendar_independently_verified=False,
        capture_enabled=False,activation_authorized=False,prospective_receipt=False,live_promotion_authorized=False,orders_enabled=False)

def read(dsn,now):
    import psycopg
    from forward_shadow.daily_archive import publication_scope
    _,expected,deferred=publication_scope(now)
    with psycopg.connect(dsn,connect_timeout=8) as db,db.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute("SET LOCAL statement_timeout='20s'")
        cur.execute('SELECT current_database()')
        require(cur.fetchone()==('neondb',),'db identity')
        cur.execute("SELECT to_regclass('nova_max_checkpoint_v1.seed'),to_regclass('nova_krx_daily_v1.daily'),to_regclass('nova_aae_etf_daily_v1.daily')")
        seed_table,stock_table,etf_table=cur.fetchone()
        seed=[];stocks=[];etfs=[]
        if seed_table:
            cur.execute("SELECT sha256,manifest_sha256,to_char(asof_day,'YYYYMMDD'),octet_length(body),encode(sha256(body),'hex') FROM nova_max_checkpoint_v1.seed LIMIT 2")
            seed=cur.fetchall()
        if stock_table:
            cur.execute('SELECT day FROM nova_krx_daily_v1.daily ORDER BY day')
            stocks=[r[0] for r in cur.fetchall()]
        if etf_table:
            cur.execute('SELECT day FROM nova_aae_etf_daily_v1.daily ORDER BY day')
            etfs=[r[0] for r in cur.fetchall()]
    out=assess(expected,seed,stocks,etfs);out.update(deferred=deferred,etf_table_present=etf_table is not None)
    return out

def self_test():
    days=['20261126','20261127','20261130']
    seed=[(SHA,MANIFEST,BASE,SIZE,SHA)]
    q=assess(days,seed,days,[]);assert q['seed_hash_verified'] and q['missing_etf']==days and q['common_metadata_day']==BASE
    q=assess(days,seed,days,[days[0],days[2]]);assert q['common_metadata_day']==days[0] and q['missing_etf']==[days[1]]
    q=assess(days,seed,days,days);assert q['common_metadata_day']==days[-1] and not q['activation_authorized'] and not q['capture_enabled'] and not q['orders_enabled']
    assert not assess(days,[(SHA,MANIFEST,BASE,SIZE,'a'*64)],days,days)['seed_hash_verified']
    assert not assess(days,[],[],[])['seed_hash_verified']
    assert assess(days,seed,days+['20261201'],days)['unexpected_stock']==['20261201']
    for args in [(days+[days[-1]],seed,days,days),(days,seed+seed,days,days),(days,seed,days+days,days)]:
        try:assess(*args)
        except ValueError:continue
        raise AssertionError('invalid metadata accepted')
    print('NOVA_MAX_READINESS_TEST_OK')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');a=p.parse_args()
    if a.test:self_test()
    else:
        try:print(json.dumps(read(os.environ['DATABASE_URL'],datetime.now(ZoneInfo('Asia/Seoul'))),allow_nan=False))
        except Exception:raise SystemExit('MAX_READINESS_UNAVAILABLE') from None
