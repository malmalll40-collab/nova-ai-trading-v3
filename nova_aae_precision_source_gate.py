"""Research-only data validation, no network, DB writes, receipts or activation."""
import math,re
from datetime import date
LABELS={'코스피 200':'KOSPI','코스닥 150':'KOSDAQ'}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def day_ok(day):
    return isinstance(day,str) and re.fullmatch(r'\d{8}',day) and date.fromisoformat(day).strftime('%Y%m%d')==day
def etf_proxy(day,rows):
    require(day_ok(day) and isinstance(rows,list) and rows,'ETF empty/date')
    vals={m:[] for m in LABELS.values()};codes=set()
    for r in rows:
        require(r['BAS_DD']==day,'ETF day mismatch')
        c=r['ISU_CD'];require(isinstance(c,str) and c and c not in codes,'ETF duplicate');codes.add(c)
        m=LABELS.get(r.get('IDX_IND_NM'))
        if m is None:continue
        try:x=float(str(r.get('OBJ_STKPRC_IDX')).replace(',',''))
        except (ValueError,TypeError):continue
        if math.isfinite(x) and x>0:vals[m].append(x)
    require(all(len(v)>=2 and len(set(v))==1 for v in vals.values()),'ETF proxy consensus unavailable')
    return {m:v[0] for m,v in vals.items()}
def inventory(day,rows,verified_codes):
    # Expected inventory must be obtained independently for the actual day.
    require(day_ok(day) and isinstance(verified_codes,dict) and set(verified_codes)=={'KOSPI','KOSDAQ'},'inventory scope')
    got={m:set() for m in verified_codes}
    for r in rows:
        m=r['MKT_NM'];c=r['ISU_CD']
        require(r['BAS_DD']==day and m in got and isinstance(c,str) and re.fullmatch('[0-9A-Z]{6}',c) and c not in got[m],'stock identity')
        got[m].add(c)
    require(not got['KOSPI'] & got['KOSDAQ'],'cross-market duplicate')
    for m in got:
        e=verified_codes[m]
        require(isinstance(e,list) and e and len(e)==len(set(e)) and all(isinstance(c,str) and re.fullmatch('[0-9A-Z]{6}',c) for c in e),'expected inventory')
        require(got[m]==set(e),'stock inventory mismatch')
    return {m:len(v) for m,v in got.items()}
def readiness(expected_days,snapshots,etf_days):
    require(expected_days==sorted(set(expected_days)) and all(day_ok(d) for d in expected_days),'calendar sequence')
    by={}
    for r in snapshots:
        d=r['day'];require(d not in by and day_ok(d),'snapshot duplicate/date');by[d]=r
    require(len(etf_days)==len(set(etf_days)) and all(day_ok(d) for d in etf_days),'ETF date sequence')
    return dict(missing_stock_days=[d for d in expected_days if d not in by],unverified_stock_days=[d for d in expected_days if d in by and by[d]['inventory_verified'] is not True],missing_etf_proxy_days=[d for d in expected_days if d not in etf_days],activation_authorized=False,prospective_receipt=False,orders_enabled=False,diagnostic_only=True)
def self_test():
    d='20261125';rows=[dict(BAS_DD=d,ISU_CD=str(i),IDX_IND_NM=lab,OBJ_STKPRC_IDX=str(n)) for i,(lab,n) in enumerate([('코스피 200',100),('코스피 200',100),('코스닥 150',200),('코스닥 150',200)])]
    assert etf_proxy(d,rows)=={'KOSPI':100,'KOSDAQ':200}
    s=[dict(BAS_DD=d,ISU_CD='000001',MKT_NM='KOSPI'),dict(BAS_DD=d,ISU_CD='000002',MKT_NM='KOSDAQ')];e={'KOSPI':['000001'],'KOSDAQ':['000002']}
    assert inventory(d,s,e)=={'KOSPI':1,'KOSDAQ':1}
    tests=[lambda:etf_proxy(d,rows[:-1]),lambda:etf_proxy(d,rows+[rows[0]]),lambda:etf_proxy('20261126',rows),lambda:etf_proxy(d,[dict(x,OBJ_STKPRC_IDX='101') if i==0 else x for i,x in enumerate(rows)]),lambda:inventory(d,s[:-1],e),lambda:inventory(d,s+s[:1],e),lambda:inventory('20261126',s,e),lambda:readiness([d,d],[],[])]
    for t in tests:
        try:t()
        except ValueError:continue
        raise AssertionError('bad source accepted')
    q=readiness([d,'20261126'],[dict(day=d,inventory_verified=False)],[d])
    assert q['missing_stock_days']==['20261126'] and q['unverified_stock_days']==[d] and q['missing_etf_proxy_days']==['20261126'] and not q['activation_authorized']
    print('PRECISION_SOURCE_GATE_TEST_OK')
if __name__=='__main__':self_test()
