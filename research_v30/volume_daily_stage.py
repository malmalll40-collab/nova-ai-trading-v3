"""Daily historical staging, not a prospective signal or trading process.
Uses the operator-created nova_research database and existing staging tables.
No DDL, no retries, no overwrite. A separate DBA-provisioned attempt ledger
prevents repeated provider calls after an uncertain interruption.
"""
import hashlib
import json
import os
import argparse
from datetime import datetime, timezone
from research_v30.forward_krx_daily import KST, MARKETS, fetch, normalize, index_row

def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)

def collect(day,key,request=fetch):
    stocks=[]; indices=[]
    for market,(st,ix,_) in MARKETS.items():
        stocks.extend(normalize(request(st,day,key),market,day))
        indices.append(index_row(request(ix,day,key),market,day))
    if len({r["ISU_CD"] for r in stocks})!=len(stocks):
        raise ValueError("cross-market duplicate")
    stocks.sort(key=lambda r:(r["market"],r["ISU_CD"]))
    indices.sort(key=lambda r:r["market"])
    digest=hashlib.sha256(canonical({"stocks":stocks,"indices":indices}).encode()).hexdigest()
    return stocks,indices,digest

def verify(conn,iso,expected=None):
    manifest=conn.execute("SELECT digest,inventory_verified FROM nova_volume_stage.snapshot WHERE day=%s",(iso,)).fetchone()
    if not manifest or manifest[1] is not False:
        raise ValueError("missing or unexpected manifest")
    stocks=conn.execute("SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code",(iso,)).fetchall()
    indices=conn.execute("SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market",(iso,)).fetchall()
    if any(c!=r["ISU_CD"] or m!=r["market"] or r["BAS_DD"]!=iso.replace("-","") for c,m,r in stocks) or any(m!=r["market"] or r["day"]!=iso.replace("-","") for m,r in indices):
        raise ValueError("row key mismatch")
    if not stocks or {m for _,m,_ in stocks}!=set(MARKETS) or len(indices)!=2 or {m for m,_ in indices}!=set(MARKETS):
        raise ValueError("incomplete snapshot")
    digest=hashlib.sha256(canonical({"stocks":[r for _,_,r in stocks],"indices":[r for _,r in indices]}).encode()).hexdigest()
    if digest!=manifest[0] or (expected is not None and digest!=expected):
        raise ValueError("readback mismatch")
    return {"stock_rows":len(stocks),"index_rows":len(indices),"payload_sha256":digest}

def stage(day,dsn,key,request=fetch):
    from psycopg import connect
    from psycopg.conninfo import conninfo_to_dict
    iso=datetime.strptime(day,"%Y%m%d").date().isoformat()
    if day!=iso.replace("-","") or iso<="2026-11-25" or iso>=datetime.now(KST).date().isoformat():
        raise ValueError("only completed dates after cutoff")
    if not key:
        raise ValueError("missing authorized KRX key")
    p=conninfo_to_dict(dsn)
    if p.get("dbname")!="nova_research" or not p.get("host","").endswith(".neon.tech") or "," in p.get("host","") or p.get("hostaddr") or p.get("sslmode") not in ("require","verify-ca","verify-full"):
        raise ValueError("dedicated Neon TLS DSN required")
    return _stage_transaction(day,iso,key,lambda:connect(dsn,connect_timeout=10),request)

def _stage_transaction(day,iso,key,connect_db,request):
    """Private transaction core; production caller checks dedicated Neon DSN."""
    from psycopg.types.json import Jsonb
    with connect_db() as c:
        if c.execute("SELECT current_database()").fetchone()[0]!="nova_research":
            raise ValueError("wrong database")
        c.execute("SET LOCAL statement_timeout='60s'")
        old=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(iso,)).fetchone()
        if old:
            return dict(status="EXISTING_SNAPSHOT_READBACK_OK",**verify(c,iso,old[0]),orders_enabled=False,prospective_activation=False,independent_inventory_verified=False)
        claim=c.execute("INSERT INTO nova_volume_stage.collection_attempt(day) VALUES(%s) ON CONFLICT DO NOTHING RETURNING day",(iso,)).fetchone()
        if not claim:
            return {"status":"PRIOR_ATTEMPT_EXISTS_NO_RETRY","orders_enabled":False,"prospective_activation":False}
    # Durable claim committed before provider IO. Failure leaves claim, no retry.
    stocks,indices,digest=collect(day,key,request)
    with connect_db() as c:
        c.execute("SET LOCAL statement_timeout='60s'")
        c.execute("INSERT INTO nova_volume_stage.snapshot(day,digest) VALUES(%s,%s)",(iso,digest))
        with c.cursor() as cur:
            cur.executemany("INSERT INTO nova_volume_stage.stock(day,code,market,payload) VALUES(%s,%s,%s,%s)",[(iso,r["ISU_CD"],r["market"],Jsonb(r)) for r in stocks])
            cur.executemany("INSERT INTO nova_volume_stage.market_index(day,market,payload) VALUES(%s,%s,%s)",[(iso,r["market"],Jsonb(r)) for r in indices])
        verify(c,iso,digest)
    with connect_db() as c:
        c.execute("SET TRANSACTION READ ONLY")
        result=verify(c,iso,digest)
    return dict(status="HISTORICAL_STAGE_COMMIT_READBACK_OK",**result,orders_enabled=False,prospective_activation=False,independent_inventory_verified=False)

def self_test():
    day="20261127"; calls=[]
    def request(endpoint,d,key):
        calls.append(endpoint)
        for i,(m,(st,ix,name)) in enumerate(MARKETS.items()):
            if endpoint==st:
                return [dict(BAS_DD=d,MKT_NM=m,ISU_CD=f"{i+1:06}",TDD_CLSPRC="100",CMPPREVDD_PRC="0",TDD_OPNPRC="100",TDD_HGPRC="100",TDD_LWPRC="100",ACC_TRDVOL="100",ACC_TRDVAL="10000",MKTCAP="100000",LIST_SHRS="1000")]
            if endpoint==ix:
                return [dict(BAS_DD=d,IDX_NM=name,CLSPRC_IDX="1000.1")]
        raise AssertionError("unexpected endpoint")
    s,i,h=collect(day,"synthetic",request)
    assert len(s)==2 and len(i)==2 and len(h)==64 and len(calls)==4
    assert h==collect(day,"synthetic",request)[2]
    try:
        collect(day,"synthetic",lambda *a:[])
    except ValueError:
        pass
    else:
        raise AssertionError("accepted empty market")
    print("Synthetic collector checks passed; no remote calls.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--day")
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        self_test();return
    if not a.day:
        p.error("explicit completed session required")
    dsn=os.getenv("NOVA_VOLUME_RESEARCH_DSN")
    key=os.getenv("NOVA_KRX_AUTH_KEY")
    if not dsn or not key:
        print(json.dumps({"status":"NOT_CONFIGURED","orders_enabled":False}))
        return
    try:
        result=stage(a.day,dsn,key)
    except Exception as exc:
        result={"status":"BLOCKED_OR_UNCERTAIN","error_type":type(exc).__name__,"orders_enabled":False,"prospective_activation":False}
    print(json.dumps(result,ensure_ascii=False))
if __name__=="__main__":
    main()
