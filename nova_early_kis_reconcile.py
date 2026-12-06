"""Fixed Dec 7 research-only reconciliation. No provider calls, writes or signals."""
import argparse,gzip,hashlib,io,json,os
from datetime import datetime
from nova_early_kis_daily import KST,PANEL,compare,require
from nova_early_kis_store import SLOTS,validate
from nova_aae_precision_runtime_readback import unpack_stock,NUMERIC,MARKETS

DAY='20261207'
MARKET={'005930':'KOSPI','000660':'KOSPI','247540':'KOSDAQ','086520':'KOSDAQ'}
ELIGIBLE=datetime(2026,12,8,8,tzinfo=KST)
LIMIT=64*1024*1024

def reference(row):
    if row is None:return None
    day,packed,digest,n,summary=row
    require(day==DAY and len(packed)<=LIMIT,'reference scope')
    with gzip.GzipFile(fileobj=io.BytesIO(bytes(packed))) as f:raw=f.read(LIMIT+1)
    require(0<len(raw)<=LIMIT and hashlib.sha256(raw).hexdigest()==digest,'reference digest')
    payload=json.loads(raw)
    require(set(payload)=={'stk_bydd_trd','ksq_bydd_trd','kospi_dd_trd','kosdaq_dd_trd'},'services')
    stocks,_=unpack_stock(payload,day)
    counts={m:sum(v[0]==m for v in stocks.values()) for m in MARKETS}
    require(summary.get('day')==DAY and summary.get('source')=='KRX_OFFICIAL' and summary.get('complete') is True and summary.get('market_counts')==counts and n==len(stocks),'reference metadata')
    out={}
    for code in PANEL:
        if code in stocks:
            m,*nums=stocks[code];require(m==MARKET[code],'reference market')
            out[code]=dict(BAS_DD=DAY,ISU_CD=code,**dict(zip(NUMERIC,nums)))
    return out

def assess(claims,rows,ref,now):
    require(now.utcoffset() is not None,'clock')
    claims=set(claims);require(claims<=SLOTS,'slot identity')
    seen={}
    for slot,code,raw,h,obs in rows:
        require(slot in claims and (slot,code) not in seen,'observation inventory')
        require(validate(slot,code,raw,obs)==h,'observation hash')
        seen[slot,code]=obs
    eligible=now.astimezone(KST)>=ELIGIBLE
    require(eligible or ref is None,'premature reference')
    reports=[]
    for slot in sorted(SLOTS):
        items=[];matched=0
        for code in PANEL:
            o=seen.get((slot,code))
            if o is None:state='OBSERVATION_MISSING'
            elif not eligible:state='REFERENCE_NOT_YET_ELIGIBLE'
            elif ref is None:state='REFERENCE_ARCHIVE_MISSING'
            elif code not in ref:state='REFERENCE_SYMBOL_MISSING'
            else:
                try:q=compare(o,ref[code])
                except (KeyError,ValueError,TypeError):state='REFERENCE_BAR_INVALID'
                else:
                    state='EXACT_SIX_FIELDS' if q['all_six_equal'] else 'FIELD_MISMATCH'
                    matched+=int(q['all_six_equal'])
                    items.append(dict(code=code,state=state,exact=q['exact'],volume_delta_pct=q['volume_delta_pct'],turnover_delta_pct=q['turnover_delta_pct']))
                    continue
            items.append(dict(code=code,state=state))
        reports.append(dict(slot=slot,claimed=slot in claims,observed=sum((slot,c) in seen for c in PANEL),exact_six=matched,items=items))
    return dict(state='BLOCKED_RESEARCH_ONLY',reference_eligible=eligible,reference_archive_hash_verified=ref is not None,slots=reports,observations=len(seen),inventory_verified=False,external_timestamp_verified=False,live_feature_parity_verified=False,activation_authorized=False,orders_enabled=False)

def run(dsn,now):
    import psycopg
    with psycopg.connect(dsn,connect_timeout=8) as db,db.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute("SET LOCAL statement_timeout='20s'")
        cur.execute('SELECT current_database(),current_user')
        require(cur.fetchone()==('neondb','neondb_owner'),'db identity')
        cur.execute('SELECT slot_at FROM nova_early_kis_v1.slot')
        claims=[r[0].astimezone(KST).isoformat() for r in cur.fetchall()]
        cur.execute('SELECT slot_at,code,raw_text,raw_sha256,evidence FROM nova_early_kis_v1.observation')
        rows=[(s.astimezone(KST).isoformat(),c,t,h,e) for s,c,t,h,e in cur.fetchall()]
        ref=None
        if now.astimezone(KST)>=ELIGIBLE:
            cur.execute('SELECT day,body,digest,stock_rows,summary FROM nova_krx_daily_v1.daily WHERE day=%s',(DAY,))
            ref=reference(cur.fetchone())
    return assess(claims,rows,ref,now)

def self_test():
    from nova_early_kis_daily import observation
    slot=min(SLOTS);at=datetime.fromisoformat(slot);c=PANEL[0]
    raw={'rt_cd':'0','output2':[dict(stck_bsop_date=DAY,stck_oprc='100',stck_hgpr='110',stck_lwpr='90',stck_clpr='105',acml_vol='1000',acml_tr_pbmn='100000')]}
    obs=observation(raw,DAY,c,at,at)
    row=(slot,c,json.dumps(raw,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False),obs['response_sha256'],obs)
    k=dict(BAS_DD=DAY,ISU_CD=c,TDD_OPNPRC=100,TDD_HGPRC=110,TDD_LWPRC=90,TDD_CLSPRC=105,ACC_TRDVOL=1000,ACC_TRDVAL=100000)
    assert assess([],[],None,at)['observations']==0
    assert assess([slot],[row],None,at)['slots'][0]['items'][0]['state']=='REFERENCE_NOT_YET_ELIGIBLE'
    assert assess([slot],[row],None,ELIGIBLE)['slots'][0]['items'][0]['state']=='REFERENCE_ARCHIVE_MISSING'
    assert assess([slot],[row],{c:k},ELIGIBLE)['slots'][0]['exact_six']==1
    assert assess([slot],[row],{c:dict(k,ACC_TRDVOL=1200)},ELIGIBLE)['slots'][0]['items'][0]['state']=='FIELD_MISMATCH'
    assert assess([slot],[row],{},ELIGIBLE)['slots'][0]['items'][0]['state']=='REFERENCE_SYMBOL_MISSING'
    for fn in (lambda:assess([slot],[row,row],None,at),lambda:assess([], [row],None,at),lambda:assess([slot],[row],{c:k},at)):
        try:fn()
        except ValueError:continue
        raise AssertionError('invalid comparison accepted')
    print('EARLY_KIS_RECONCILIATION_SYNTHETIC_OK')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');a=p.parse_args()
    if a.test:self_test()
    else:
        try:print(json.dumps(run(os.environ['DATABASE_URL'],datetime.now(KST)),allow_nan=False))
        except Exception:raise SystemExit('EARLY_RECONCILIATION_UNAVAILABLE') from None
