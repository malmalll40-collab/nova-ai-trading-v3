"""Authenticated read-only ETF information; not a recommendation or company financial score."""
import gzip,hashlib,io,json,re,math,os
from decimal import Decimal
from datetime import datetime
from nova_aae_common_watermark import read_status
from forward_shadow import etf_daily as e
VERSION='NOVA-AAE-ETF-INFO-V1'
def args(query):
    if not isinstance(query,str) or len(query.strip())>60 or any(ord(c)<32 for c in query):raise ValueError('query')
    return query.strip()
def envelope(w):
    return dict(version=VERSION,state='DATA_NOT_READY' if not w['etf_rows'] else 'RECOMMENDATION_NOT_VALIDATED',latest_etf_day=w['etf_latest_reported'],latest_stock_day=w['stock_latest_reported'],common_day=w['common_contiguous_metadata_day'],latest_eligible_day=w['latest_eligible_day'],missing_days=w['etf_missing'],stored_rows=w['etf_rows'],historical_archive_through='20261125',historical_archive_online=False,search_available=bool(w['etf_rows']),recommendations_available=False,orders_enabled=False,inventory_verified=False,company_financial_score_applicable=False,disclosures_available=False,news_available=False,distribution_available=False,fee_available=False,holdings_available=False,tracking_error_available=False,rows=[])
def lookup(payload,query):
    if not query:return []
    q=query.casefold()
    hits=[r for r in payload['OutBlock_1'] if q==r['ISU_CD'].casefold() or q in r['ISU_NM'].casefold()]
    hits.sort(key=lambda r:(r['ISU_CD'].casefold()!=q,r['ISU_NM'].casefold()!=q,r['ISU_CD']))
    def numeric(r,k,positive=False):
        v=r.get(k)
        if v is None or str(v).strip() in ('','-','N/A'):return None
        try:
            x=Decimal(str(v).replace(',','').strip())
            if not x.is_finite() or (positive and x<=0):return None
            return str(x)
        except Exception:return None
    out=[]
    for r in hits[:20]:
        p=numeric(r,'TDD_CLSPRC',True);nav=numeric(r,'NAV',True)
        premium=None
        if p is not None and nav is not None:premium=str(((Decimal(p)/Decimal(nav)-1)*100).quantize(Decimal('.0001')))
        out.append(dict(code=r['ISU_CD'],name=r['ISU_NM'],close=p,nav=nav,premium_pct=premium,net_assets=numeric(r,'INVSTASST_NETASST_TOTAMT',True),turnover=numeric(r,'ACC_TRDVAL'),listed_units=numeric(r,'LIST_SHRS',True),index_name=r['IDX_IND_NM'] if isinstance(r['IDX_IND_NM'],str) and r['IDX_IND_NM'].strip() not in ('','-') else None,index_close=numeric(r,'OBJ_STKPRC_IDX',True),product_type='UNVERIFIED',company_financial_score=None,recommendation=None))
    return out
def read_info(dsn,query,now):
    query=args(query);w=read_status(dsn,now);out=envelope(w)
    if not query or not out['search_available']:return out
    import psycopg
    with psycopg.connect(dsn,connect_timeout=8) as db:
        with db.cursor() as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute("SET LOCAL statement_timeout='8s'")
            d=out['latest_etf_day']
            cur.execute('SELECT body,digest,prior_count,summary FROM nova_aae_etf_daily_v1.daily WHERE day=%s',(d,))
            r=cur.fetchone()
            if r is None:raise ValueError('missing latest')
            packed,h,prior,summary=r
            if e.verify(bytes(packed),h,d,prior)!=summary:raise ValueError('metadata mismatch')
            with gzip.GzipFile(fileobj=io.BytesIO(bytes(packed))) as f:raw=f.read(e.MAX_RAW+1)
            if len(raw)>e.MAX_RAW or hashlib.sha256(raw).hexdigest()!=h:raise ValueError('hash')
            out['rows']=lookup(json.loads(raw),query)
            out['payload_verified']=True
    return out
def self_test():
    w=dict(etf_rows=0,etf_latest_reported='20261125',stock_latest_reported='20261203',common_contiguous_metadata_day='20261125',latest_eligible_day='20261203',etf_missing=['20261126'])
    o=envelope(w);assert o['state']=='DATA_NOT_READY' and not o['search_available'] and not o['recommendations_available']
    w['etf_rows']=2;o=envelope(w);assert o['search_available'] and o['state']=='RECOMMENDATION_NOT_VALIDATED'
    p={'OutBlock_1':[dict(ISU_CD='000001',ISU_NM='ETF test',TDD_CLSPRC='100',NAV='99',INVSTASST_NETASST_TOTAMT='100000',ACC_TRDVAL='0',LIST_SHRS='1000',IDX_IND_NM='Index',OBJ_STKPRC_IDX='-'),dict(ISU_CD='000002',ISU_NM='ETF sample',TDD_CLSPRC='100',NAV='-',INVSTASST_NETASST_TOTAMT='-',ACC_TRDVAL='100',LIST_SHRS='1000',IDX_IND_NM='',OBJ_STKPRC_IDX='-')]}
    a=lookup(p,'000001')[0];assert a['premium_pct']=='1.0101' and a['index_close'] is None and a['recommendation'] is None
    b=lookup(p,'sample')[0];assert b['nav'] is None and b['premium_pct'] is None and b['net_assets'] is None
    assert lookup(p,'unknown')==[] and lookup(p,'')==[]
    print('AAE_ETF_INFO_OK')
if __name__=='__main__':self_test()
