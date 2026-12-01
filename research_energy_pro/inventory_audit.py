"""Read-only KRX separate reference inventory comparison; never certify a cohort."""
import argparse
import hashlib
import json
import os
import re
from datetime import date,datetime
from research_energy_pro.cloud_runner import conn,identity,verify_snapshot,KST
from research_energy_pro.selector import canonical

ENDPOINTS={"KOSPI":"sto/stk_isu_base_info","KOSDAQ":"sto/ksq_isu_base_info"}

def inventory(rows,market,day):
    if not rows or market not in ENDPOINTS:raise ValueError("empty inventory")
    seen=set()
    for r in rows:
        code=r["ISU_SRT_CD"]
        if not isinstance(code,str) or not re.fullmatch(r"[0-9A-Z]{6}",code) or code in seen:raise ValueError("inventory code")
        if r.get("BAS_DD",day)!=day or r["MKT_TP_NM"]!=market:raise ValueError("inventory identity")
        listed=r["LIST_DD"].replace("-","")
        if not re.fullmatch(r"[0-9]{8}",listed) or date.fromisoformat(listed)>date.fromisoformat(day):raise ValueError("listing date")
        seen.add(code)
    return seen

def compare(day,stocks,reference):
    if set(reference)!=set(ENDPOINTS):raise ValueError("reference markets")
    stock_sets={m:set() for m in ENDPOINTS}
    for r in stocks:
        m,c=r["market"],r["ISU_CD"]
        if r["BAS_DD"]!=day or c in stock_sets[m]:raise ValueError("staged identity")
        stock_sets[m].add(c)
    refs={m:inventory(reference[m],m,day) for m in ENDPOINTS}
    if refs["KOSPI"]&refs["KOSDAQ"] or stock_sets["KOSPI"]&stock_sets["KOSDAQ"]:
        raise ValueError("cross-market duplicate")
    result={}
    for m in ENDPOINTS:
        a,b=stock_sets[m],refs[m]
        if not a:raise ValueError("empty staged market")
        result[m]=dict(staged=len(a),reference=len(b),missing=len(b-a),extra=len(a-b),
            reference_codes_sha256=hashlib.sha256(canonical(sorted(b)).encode()).hexdigest())
    match=all(r["missing"]==r["extra"]==0 for r in result.values())
    return dict(day=day,status="REFERENCE_SET_MATCH" if match else "REFERENCE_SET_MISMATCH",
        markets=result,inventory_verified=False,calendar_verified=False,orders_enabled=False,
        prospective_receipt=False,source="Separate KRX stock basic-info endpoints; same provider, not independent publication timestamp or authorization proof")

def run(dsn,key,day,enabled):
    if enabled!="1" or not key:raise ValueError("explicit source access opt-in required")
    if not re.fullmatch(r"[0-9]{8}",day) or not date(2026,11,25)<date.fromisoformat(day)<datetime.now(KST).date():
        raise ValueError("completed prior date required")
    # No provider calls without an already saved, verified snapshot.
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research")
        iso=date.fromisoformat(day).isoformat()
        m=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(iso,)).fetchone()
        if not m:raise ValueError("no saved snapshot")
        s=c.execute("SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code",(iso,)).fetchall()
        i=c.execute("SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market",(iso,)).fetchall()
        stocks,_=verify_snapshot(day,m[0],s,i)
    from research_v30.forward_krx_daily import fetch
    reference={m:fetch(endpoint,day,key) for m,endpoint in ENDPOINTS.items()}
    return compare(day,stocks,reference)

def self_test():
    d="20261130"
    def stock(m,c):return dict(market=m,ISU_CD=c,BAS_DD=d)
    def ref(m,c):return dict(MKT_TP_NM=m,ISU_SRT_CD=c,LIST_DD="20200102")
    a=[stock("KOSPI","000001"),stock("KOSDAQ","000002")]
    b={"KOSPI":[ref("KOSPI","000001")],"KOSDAQ":[ref("KOSDAQ","000002")]}
    x=compare(d,a,b);assert x["status"]=="REFERENCE_SET_MATCH" and not x["inventory_verified"]
    y=compare(d,a,dict(b,KOSDAQ=[ref("KOSDAQ","000003")]))
    assert y["status"]=="REFERENCE_SET_MISMATCH" and y["markets"]["KOSDAQ"]["missing"]==1 and y["markets"]["KOSDAQ"]["extra"]==1
    for bad in (dict(b,KOSDAQ=[]),dict(b,KOSDAQ=[ref("KOSDAQ","000001")]),dict(b,KOSDAQ=[ref("KOSDAQ","000002")]*2),dict(b,KOSDAQ=[dict(ref("KOSDAQ","000002"),LIST_DD="20261201")])):
        try:compare(d,a,bad)
        except ValueError:pass
        else:raise AssertionError("invalid reference accepted")
    print("INVENTORY_SYNTHETIC_OK; no API calls or verification claims")

def main():
    p=argparse.ArgumentParser();p.add_argument("--day");p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test();return
    if not a.day:p.error("explicit --day YYYYMMDD")
    try:
        r=run(os.environ["NOVA_VOLUME_RESEARCH_DSN"],os.environ["NOVA_KRX_AUTH_KEY"],a.day,os.getenv("NOVA_VOLUME_COLLECTION_ENABLED"))
        print(json.dumps(r,allow_nan=False))
        if r["status"]!="REFERENCE_SET_MATCH":raise SystemExit(1)
    except Exception as e:
        print("INVENTORY_AUDIT_BLOCKED:",type(e).__name__);raise SystemExit(1) from None

if __name__=="__main__":main()
