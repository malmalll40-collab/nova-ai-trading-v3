"""Read-only common stock/ETF metadata watermark. Never moves or deletes archives."""
import argparse
import json
import os
import re
from datetime import datetime
from nova_aae_retention import cutoff, day

BASE='20261125'
VERSION='NOVA-AAE-COMMON-WATERMARK-V1'

def require(ok,reason):
    if not ok:raise ValueError(reason)

def checked(rows,kind):
    out={}
    for d,n,h,s in rows:
        day(d)
        require(d>BASE and d not in out and type(n) is int and n>0,'INVALID_DAY_OR_COUNT')
        require(isinstance(h,str) and re.fullmatch('[0-9a-f]{64}',h),'INVALID_DIGEST')
        require(isinstance(s,dict) and s.get('day')==d and s.get('source')=='KRX_OFFICIAL','INVALID_SOURCE_METADATA')
        if kind=='stock':
            counts=s.get('market_counts')
            require(s.get('complete') is True and isinstance(counts,dict) and set(counts)=={'KOSPI','KOSDAQ'} and all(type(x) is int and x>0 for x in counts.values()) and sum(counts.values())==n,'INVALID_STOCK_METADATA')
        else:
            require(s.get('rows')==n and type(s.get('traded')) is int and 0<s['traded']<=n and s.get('orders_enabled') is False,'INVALID_ETF_METADATA')
        out[d]=n
    return out

def assess(eligible,deferred,stocks,etfs,*,etf_table_present):
    require(eligible==sorted(set(eligible)) and deferred==sorted(set(deferred)) and not set(eligible)&set(deferred),'INVALID_CALENDAR')
    require(all(day(x)>day(BASE) for x in eligible+deferred),'INVALID_CALENDAR_SCOPE')
    require(type(etf_table_present) is bool and (etf_table_present or not etfs),'ETF_TABLE_SCOPE')
    st=checked(stocks,'stock');et=checked(etfs,'etf')
    missing_s=[d for d in eligible if d not in st]
    missing_e=[d for d in eligible if d not in et]
    unexpected_s=sorted(set(st)-set(eligible))
    unexpected_e=sorted(set(et)-set(eligible))
    common=BASE
    for d in eligible:
        if d not in st or d not in et:break
        common=d
    reasons=['FULL_ARCHIVE_AND_INDEPENDENT_BACKUP_RESTORE_NOT_VERIFIED','PAYLOAD_AND_INVENTORY_NOT_REVERIFIED']
    if not etf_table_present:reasons.append('ETF_TABLE_NOT_INITIALIZED')
    if missing_s:reasons.append('STOCK_GAPS')
    if missing_e:reasons.append('ETF_GAPS')
    if unexpected_s or unexpected_e:reasons.append('UNEXPECTED_STORED_DAYS')
    if deferred:reasons.append('PUBLICATION_PENDING')
    return dict(version=VERSION,base_through=BASE,eligible_sessions=len(eligible),latest_eligible_day=max(eligible,default=BASE),
        stock_latest_reported=max(st,default=BASE),stock_rows=sum(st.values()),stock_missing=missing_s,stock_unexpected=unexpected_s,
        etf_latest_reported=max(et,default=BASE),etf_rows=sum(et.values()),etf_missing=missing_e,etf_unexpected=unexpected_e,
        deferred=deferred,etf_table_present=etf_table_present,common_contiguous_metadata_day=common,
        preview_cutoff_inclusive=cutoff(common),blockers=reasons,raw_payloads_verified=False,calendar_independently_verified=False,
        historical_index_coverage_verified=False,inventory_verified=False,backup_verified=False,restore_verified=False,
        retention_advance_authorized=False,physical_delete_enabled=False,training_ready=False,orders_enabled=False)

def read_status(dsn,now):
    from forward_shadow import daily_archive as a
    import psycopg
    _,eligible,deferred=a.publication_scope(now)
    with psycopg.connect(dsn,connect_timeout=8) as db:
        with db.cursor() as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute("SET LOCAL statement_timeout='8s'")
            cur.execute("SELECT to_regclass('nova_krx_daily_v1.daily'),to_regclass('nova_aae_etf_daily_v1.daily')")
            stock_table,etf_table=cur.fetchone()
            require(stock_table is not None,'STOCK_TABLE_NOT_INITIALIZED')
            cur.execute('SELECT day,stock_rows,digest,summary FROM nova_krx_daily_v1.daily ORDER BY day')
            stocks=cur.fetchall()
            etfs=[]
            if etf_table is not None:
                cur.execute('SELECT day,rows,digest,summary FROM nova_aae_etf_daily_v1.daily ORDER BY day')
                etfs=cur.fetchall()
    return assess(eligible,deferred,stocks,etfs,etf_table_present=etf_table is not None)

def self_test():
    days=['20261126','20261127','20261130'];h='a'*64
    def s(d):return (d,3,h,dict(day=d,source='KRX_OFFICIAL',complete=True,market_counts={'KOSPI':1,'KOSDAQ':2}))
    def e(d):return (d,2,h,dict(day=d,source='KRX_OFFICIAL',rows=2,traded=1,orders_enabled=False))
    stocks=list(map(s,days))
    r=assess(days,[],stocks,[],etf_table_present=False)
    assert r['common_contiguous_metadata_day']==BASE and r['etf_missing']==days
    r=assess(days,[],stocks,[e(days[0]),e(days[2])],etf_table_present=True)
    assert r['common_contiguous_metadata_day']==days[0] and r['etf_missing']==[days[1]]
    r=assess(days,[],stocks,list(map(e,days)),etf_table_present=True)
    assert r['common_contiguous_metadata_day']==days[-1] and not r['retention_advance_authorized'] and not r['physical_delete_enabled']
    r=assess(days,['20261201'],stocks,[*map(e,days),e('20261201')],etf_table_present=True)
    assert r['etf_unexpected']==['20261201'] and 'PUBLICATION_PENDING' in r['blockers']
    for bad in ([s(days[0]),s(days[0])],[(days[0],3,'bad',s(days[0])[3])]):
        try:assess(days,[],bad,[],etf_table_present=False)
        except ValueError:pass
        else:raise AssertionError('corrupt metadata accepted')
    print('AAE_COMMON_WATERMARK_OK')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');a=p.parse_args()
    if a.test:self_test()
    else:
        from zoneinfo import ZoneInfo
        try:print(json.dumps(read_status(os.environ['DATABASE_URL'],datetime.now(ZoneInfo('Asia/Seoul'))),ensure_ascii=False,allow_nan=False))
        except Exception:raise SystemExit('AAE_COMMON_WATERMARK_UNAVAILABLE') from None
