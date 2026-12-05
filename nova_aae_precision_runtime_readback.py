"""Read-only runtime source reconciliation for Precision Union.
No collection, training, receipt generation, writes or activation.
Run with explicit published day and existing authorized DSNs.
"""
import argparse,gzip,io,json,os,re
from decimal import Decimal
from datetime import datetime
from zoneinfo import ZoneInfo
from nova_aae_precision_source_gate import day_ok,etf_proxy,require
BASE='20261125'
MARKETS={'KOSPI':'stk_bydd_trd','KOSDAQ':'ksq_bydd_trd'}
INDEX_SERVICES={'KOSPI':'kospi_dd_trd','KOSDAQ':'kosdaq_dd_trd'}
NUMERIC=('TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','TDD_CLSPRC','CMPPREVDD_PRC','ACC_TRDVOL','ACC_TRDVAL','LIST_SHRS','MKTCAP')
STAGE_FIELDS={'BAS_DD','ISU_CD','market',*NUMERIC}
def integer(v):
    require(type(v) in (str,int),'stock number type')
    s=str(v).replace(',','').strip()
    require(re.fullmatch(r'[+-]?\d+',s),'stock number')
    return int(s)
def normalized(rows,day,stage=False):
    require(day_ok(day) and isinstance(rows,list) and rows,'stock rows')
    out={}
    for r in rows:
        m=r['market'] if stage else r['MKT_NM']
        c=r['ISU_CD']
        require(r['BAS_DD']==day and m in MARKETS and isinstance(c,str) and re.fullmatch('[0-9A-Z]{6}',c) and c not in out,'stock identity')
        if stage:require(set(r)==STAGE_FIELDS,'stage fields')
        nums=tuple(integer(r[k]) for k in NUMERIC)
        require(all(v>=0 for k,v in zip(NUMERIC,nums) if k!='CMPPREVDD_PRC'),'negative stock number')
        out[c]=(m,*nums)
    require(set(v[0] for v in out.values())==set(MARKETS),'stock market coverage')
    return out
def positive_decimal(x):
    v=Decimal(str(x).replace(',','').strip())
    require(v.is_finite() and v>0,'index price')
    return v
def unpack_stock(payload,day):
    rows=[];idx={}
    for m,service in MARKETS.items():
        raw=payload[service]['OutBlock_1']
        require(isinstance(raw,list) and raw and all(r.get('MKT_NM')==m for r in raw),'archive market')
        rows.extend(raw)
    stock=normalized(rows,day)
    for m,service in INDEX_SERVICES.items():
        names={'KOSPI':{'코스피','KOSPI'},'KOSDAQ':{'코스닥','KOSDAQ'}}[m]
        raw=payload[service]['OutBlock_1']
        require(isinstance(raw,list) and raw and all(r.get('BAS_DD')==day for r in raw),'index date')
        hits=[r for r in raw if r.get('IDX_NM') in names]
        require(len(hits)==1,'index selection')
        idx[m]=positive_decimal(hits[0]['CLSPRC_IDX'])
    return stock,idx
def compare(day,archive,stage,stage_idx,etf_rows,inventory_flag=False):
    out=dict(day=day,archive_present=archive is not None,stage_present=stage is not None,
        etf_present=etf_rows is not None,stock_value_parity=None,stock_index_parity=None,
        etf_proxy_validated=False,proxy=None,inventory_verified_flag=inventory_flag is True,
        official_inventory_proof_verified=False,official_calendar_verified=False,
        live_feature_parity_verified=False,activation_authorized=False,prospective_receipt=False,
        orders_enabled=False,diagnostic_only=True)
    blockers=[]
    if archive is None:blockers.append('MISSING_STOCK_ARCHIVE')
    if stage is None:blockers.append('MISSING_STAGE_SNAPSHOT')
    if archive is not None:
        a,ai=unpack_stock(archive,day)
        out['archive_rows']=len(a)
    if stage is not None:
        s=normalized(stage,day,stage=True);out['stage_rows']=len(s)
        require(isinstance(stage_idx,list) and len(stage_idx)==2 and {r['market'] for r in stage_idx}==set(MARKETS) and all(r['day']==day for r in stage_idx),'stage index identity')
        si={r['market']:positive_decimal(r['close']) for r in stage_idx}
    if archive is not None and stage is not None:
        out['stock_value_parity']=a==s;out['stock_index_parity']=ai==si
        if a!=s:blockers.append('STOCK_VALUE_MISMATCH')
        if ai!=si:blockers.append('STOCK_INDEX_MISMATCH')
    if etf_rows is None:blockers.append('MISSING_ETF_PAYLOAD')
    else:
        out['proxy']=etf_proxy(day,etf_rows);out['etf_proxy_validated']=True
        out['etf_rows']=len(etf_rows)
    if inventory_flag is not True:blockers.append('STAGE_INVENTORY_NOT_VERIFIED')
    blockers.extend(['OFFICIAL_INVENTORY_PROOF_NOT_VERIFIED','OFFICIAL_CALENDAR_NOT_VERIFIED','PRIVATE_HISTORY_RUNTIME_NOT_CONNECTED','LIVE_FEATURE_PARITY_NOT_VERIFIED','EXTERNAL_TIMESTAMP_NOT_VERIFIED','ACTIVE_MANIFEST_NOT_FROZEN'])
    out['blockers']=blockers;out['state']='BLOCKED_RESEARCH_ONLY'
    return out
def run(day,production_dsn,research_dsn,now):
    from forward_shadow import daily_archive as a,etf_daily as e
    from research_energy_pro.cloud_runner import conn,identity,verify_snapshot
    import psycopg
    require(day_ok(day) and day>BASE and day in a.publication_scope(now)[1],'published date required')
    archive=None;etfs=None;stage=None;idx=None;flag=False
    with psycopg.connect(production_dsn,connect_timeout=8) as db,db.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute("SET LOCAL statement_timeout='15s'")
        cur.execute('SELECT current_database()')
        require(cur.fetchone()==('neondb',),'production database identity')
        cur.execute("SELECT to_regclass('nova_krx_daily_v1.daily'),to_regclass('nova_aae_etf_daily_v1.daily')")
        st,et=cur.fetchone()
        if st:
            cur.execute('SELECT body,digest,stock_rows,summary FROM nova_krx_daily_v1.daily WHERE day=%s',(day,))
            r=cur.fetchone()
            if r:
                packed,digest,n,summary=r;archive=a.verify(bytes(packed),digest,day)
                norm,_=unpack_stock(archive,day)
                require(summary.get('day')==day and summary.get('source')=='KRX_OFFICIAL' and summary.get('complete') is True and len(norm)==n,'archive metadata')
                require(summary.get('market_counts')=={m:sum(v[0]==m for v in norm.values()) for m in MARKETS},'archive market counts')
        if et:
            cur.execute('SELECT body,digest,prior_count,summary FROM nova_aae_etf_daily_v1.daily WHERE day=%s',(day,))
            r=cur.fetchone()
            if r:
                packed,digest,prior,summary=r
                require(e.verify(bytes(packed),digest,day,prior)==summary,'ETF readback metadata')
                with gzip.GzipFile(fileobj=io.BytesIO(bytes(packed))) as f:raw=f.read(e.MAX_RAW+1)
                require(len(raw)<=e.MAX_RAW,'ETF readback limit')
                etfs=json.loads(raw)['OutBlock_1']
    with conn(research_dsn,'nova_research') as db:
        identity(db,'nova_research')
        iso=datetime.strptime(day,'%Y%m%d').date()
        r=db.execute('SELECT digest,inventory_verified FROM nova_volume_stage.snapshot WHERE day=%s',(iso,)).fetchone()
        if r:
            digest,flag=r
            s=db.execute('SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code',(iso,)).fetchall()
            i=db.execute('SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market',(iso,)).fetchall()
            stage,idx=verify_snapshot(day,digest,s,i)
    return compare(day,archive,stage,idx,etfs,flag)
def self_test():
    d='20261126'
    def stock(m,c):return dict(BAS_DD=d,ISU_CD=c,MKT_NM=m,**{k:'100' for k in NUMERIC})
    raw=[stock('KOSPI','000001'),stock('KOSDAQ','000002')]
    stage=[dict(BAS_DD=d,ISU_CD=r['ISU_CD'],market=r['MKT_NM'],**{k:100 for k in NUMERIC}) for r in raw]
    idx=[dict(day=d,market=m,close='100.00') for m in MARKETS]
    a={s:{'OutBlock_1':[raw[j]]} for j,s in enumerate(MARKETS.values())}
    a.update({s:{'OutBlock_1':[dict(BAS_DD=d,IDX_NM=m,CLSPRC_IDX='100')]} for m,s in INDEX_SERVICES.items()})
    et=[dict(BAS_DD=d,ISU_CD=str(j),IDX_IND_NM=label,OBJ_STKPRC_IDX=str(val)) for j,(label,val) in enumerate([('코스피 200',100),('코스피 200',100),('코스닥 150',200),('코스닥 150',200)])]
    q=compare(d,a,stage,idx,et,True)
    assert q['stock_value_parity'] and q['stock_index_parity'] and q['proxy']=={'KOSPI':100,'KOSDAQ':200} and not q['activation_authorized']
    q=compare(d,a,stage,idx,None);assert 'MISSING_ETF_PAYLOAD' in q['blockers']
    q=compare(d,a,[dict(stage[0],ACC_TRDVAL=101),stage[1]],idx,et);assert 'STOCK_VALUE_MISMATCH' in q['blockers']
    q=compare(d,a,stage,[dict(idx[0],close='101'),idx[1]],et);assert 'STOCK_INDEX_MISMATCH' in q['blockers']
    q=compare(d,None,None,None,None);assert 'MISSING_STOCK_ARCHIVE' in q['blockers'] and 'MISSING_STAGE_SNAPSHOT' in q['blockers']
    for fn in (lambda:compare(d,a,stage+[stage[0]],idx,et),lambda:compare(d,a,stage,idx,et[:-1]),lambda:compare(d,a,stage,idx,et+[et[0]])):
        try:fn()
        except ValueError:continue
        raise AssertionError('invalid source accepted')
    print('PRECISION_RUNTIME_READBACK_TEST_OK')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');p.add_argument('--day');args=p.parse_args()
    if args.test:self_test()
    elif not args.day:p.error('explicit --day required')
    else:
        try:print(json.dumps(run(args.day,os.environ['DATABASE_URL'],os.environ['NOVA_VOLUME_RESEARCH_DSN'],datetime.now(ZoneInfo('Asia/Seoul'))),allow_nan=False))
        except Exception as exc:
            print(json.dumps(dict(state='BLOCKED_SOURCE_VALIDATION',error_type=type(exc).__name__,activation_authorized=False,orders_enabled=False)));raise SystemExit(1) from None
