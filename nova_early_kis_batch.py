"""Pure KIS multi-quote research protocol. No HTTP, DB, scheduler or signals.
Official sample: koreainvestment/open-trading-api, examples_llm/domestic_stock/
intstock_multprice. A current quote is NOT a dated completed daily bar.
"""
import hashlib,json,re
from nova_early_kis_daily import integer,require,aware
PATH='/uapi/domestic-stock/v1/quotations/intstock-multprice'
TR='FHKST11300006'
MAX_BATCH=30
MARKETS=('KOSPI','KOSDAQ')
FIELDS={'open':'inter2_oprc','high':'inter2_hgpr','low':'inter2_lwpr','current':'inter2_prpr','volume':'acml_vol','turnover':'acml_tr_pbmn'}

def batches(inventory,*,allow_mixed=False):
    """Inventory is caller-supplied, not certified; mixed codes opt-in for planning only."""
    require(type(inventory) is dict and set(inventory)==set(MARKETS),'market scope')
    require(type(allow_mixed) is bool,'mixed option')
    seen=set();included=[];excluded=[]
    for market in MARKETS:
        codes=inventory[market]
        require(isinstance(codes,(list,tuple)) and codes,'market inventory')
        for code in codes:
            require(isinstance(code,str) and re.fullmatch('[0-9A-Z]{6}',code) is not None and code not in seen,'code identity')
            seen.add(code)
            (included if allow_mixed or code.isdigit() else excluded).append(code)
    included.sort();excluded.sort()
    require(bool(included),'no supported codes')
    groups=[included[i:i+MAX_BATCH] for i in range(0,len(included),MAX_BATCH)]
    return dict(batches=groups,inventory_count=len(seen),planned_count=len(included),excluded_codes=excluded,
                requests=len(groups),inventory_verified=False,dispatch_enabled=False,activation_authorized=False,orders_enabled=False)

def params(codes):
    require(isinstance(codes,(list,tuple)) and 1<=len(codes)<=MAX_BATCH,'batch size')
    require(all(isinstance(c,str) and re.fullmatch('[0-9A-Z]{6}',c) for c in codes) and len(set(codes))==len(codes),'batch identity')
    return {k:v for i,c in enumerate(codes,1) for k,v in ((f'FID_COND_MRKT_DIV_CODE_{i}','J'),(f'FID_INPUT_ISCD_{i}',c))}

def snapshot(codes,payload,observed_at):
    """Validate exact response membership; never infer trading date from receipt clock."""
    params(codes);at=aware(observed_at)
    require(type(payload) is dict and payload.get('rt_cd')=='0','provider status')
    rows=payload.get('output');require(type(rows) is list and len(rows)==len(codes),'response coverage')
    seen={}
    for r in rows:
        require(type(r) is dict,'response row')
        code=r.get('inter_shrn_iscd')
        require(isinstance(code,str) and code in codes and code not in seen,'response identity')
        x={k:integer(r[v]) for k,v in FIELDS.items()}
        o,h,l,c,v,t=(x[k] for k in FIELDS)
        # Zero-trade and halted bars are quarantined, never silently dropped or filled.
        valid=0<l<=min(o,c)<=max(o,c)<=h and v>0 and t>0
        seen[code]=dict(values=x,usable_quote=valid)
    require(set(seen)==set(codes),'coverage')
    raw=json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
    return dict(observed_at=at.isoformat(),quotes=seen,raw_sha256=hashlib.sha256(raw).hexdigest(),
                trading_day_verified=False,session_close_verified=False,volume_basis_verified=False,turnover_unit_verified=False,
                complete_market=False,activation_authorized=False,orders_enabled=False)

def coverage(plan,received):
    expected=[c for group in plan['batches'] for c in group]
    require(len(set(expected))==len(expected)==plan['planned_count'],'plan coverage')
    seen=set();unusable=[]
    for s in received:
        for code,q in s['quotes'].items():
            require(code in expected and code not in seen,'duplicate or unexpected batch')
            seen.add(code)
            if not q['usable_quote']:unusable.append(code)
    return dict(expected=plan['inventory_count'],observed=len(seen),missing=sorted(set(expected)-seen),
                excluded=list(plan['excluded_codes']),unusable=sorted(unusable),
                planned_coverage_complete=len(seen)==len(expected),complete_market=False,activation_authorized=False,orders_enabled=False)

def self_test():
    from datetime import datetime
    from nova_early_kis_daily import KST
    inv={'KOSPI':[f'{i:06d}' for i in range(1,32)],'KOSDAQ':['000032','000033','0175C0']}
    p=batches(inv);assert [len(x) for x in p['batches']]==[30,3] and p['excluded_codes']==['0175C0']
    assert batches(inv,allow_mixed=True)['planned_count']==34
    assert len(params(p['batches'][0]))==60
    at=datetime(2026,12,7,16,tzinfo=KST)
    codes=['000001','000002']
    def row(c):return dict(inter_shrn_iscd=c,inter2_oprc='100',inter2_hgpr='110',inter2_lwpr='90',inter2_prpr='105',acml_vol='1000',acml_tr_pbmn='100000')
    raw=dict(rt_cd='0',output=[row(c) for c in reversed(codes)])
    s=snapshot(codes,raw,at);assert all(q['usable_quote'] for q in s['quotes'].values()) and not s['trading_day_verified']
    q=coverage(p,[s]);assert q['observed']==2 and len(q['missing'])==31 and not q['complete_market']
    z=snapshot(codes,dict(raw,output=[row(codes[0]),dict(row(codes[1]),acml_vol='0')]),at)
    assert coverage(p,[z])['unusable']==[codes[1]]
    bad=[lambda:batches(dict(inv,KOSDAQ=['000001'])),lambda:params(['000001']*2),lambda:params([f'{i:06d}' for i in range(31)]),lambda:snapshot(codes,dict(raw,output=[row(codes[0])]),at),lambda:snapshot(codes,dict(raw,output=[row(codes[0])]*2),at),lambda:snapshot(codes,dict(raw,output=[row(codes[0]),row('999999')]),at),lambda:coverage(p,[s,s])]
    for fn in bad:
        try:fn()
        except ValueError:continue
        raise AssertionError('invalid batch accepted')
    print('EARLY_KIS_BATCH_SYNTHETIC_OK')
if __name__=='__main__':self_test()
