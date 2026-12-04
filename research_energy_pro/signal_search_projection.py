"""Publish current completed-session research selections outside Render, without provider calls."""
import os,json,hashlib
from datetime import datetime,date
from research_energy_pro.cloud_runner import KST,analysis_publication,source,check_files,conn,identity,verify_snapshot
from research_energy_pro.selector import select,canonical
from nova_signal_search import VERSION,TABLE,checked_projection,self_test

def build(day,rows,h,markets):
    s=select(day,rows)
    out=[]
    for c in s["atr"]:
        m=markets[c]
        if m not in ("KOSPI","KOSDAQ"):raise ValueError("market")
        out.append(dict(symbol=c+(".KS" if m=="KOSPI" else ".KQ"),signals=[k for k in ("atr","energy","pro") if c in s[k]]))
    p=dict(version=VERSION,day=day,source_sha256=h,eligible_count=s["eligible_count"],scope_count=s["scope_count"],rows=out,research_only=True,inventory_verified=False,orders_enabled=False)
    b=canonical(p);h=hashlib.sha256(b.encode()).hexdigest()
    checked_projection(b,h,day)
    return b,h

def publish(dsn):
    check_files()
    eligible,_=analysis_publication(datetime.now(KST))
    if not eligible or eligible[-1]<="20261130":return dict(status="NO_PUBLISHED_SESSION")
    day=eligible[-1];iso=date.fromisoformat(day)
    with conn(dsn,"neondb") as c:
        identity(c,"neondb")
        old=c.execute(f"SELECT body,sha256 FROM {TABLE} WHERE day=%s",(iso,)).fetchone()
        if old:
            p=checked_projection(*old,day)
            return dict(status="EXISTING_SIGNAL_PROJECTION",day=day,rows=len(p["rows"]),sha256=old[1],orders_enabled=False)
    rows,h=source(dsn,day)
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research")
        m=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(iso,)).fetchone()
        if not m:raise ValueError("stage missing")
        s=c.execute("SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code",(iso,)).fetchall()
        i=c.execute("SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market",(iso,)).fetchall()
        stocks,_=verify_snapshot(day,m[0],s,i)
    body,digest=build(day,rows,h,{r["ISU_CD"]:r["market"] for r in stocks})
    with conn(dsn,"neondb") as c:
        identity(c,"neondb",False)
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",(VERSION+":"+day,))
        c.execute(f"INSERT INTO {TABLE}(day,body,sha256) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",(iso,body,digest))
        if c.execute(f"SELECT body,sha256 FROM {TABLE} WHERE day=%s",(iso,)).fetchone()!=(body,digest):raise ValueError("immutable projection")
    with conn(dsn,"neondb") as c:
        identity(c,"neondb")
        row=c.execute(f"SELECT body,sha256 FROM {TABLE} WHERE day=%s",(iso,)).fetchone()
        if row!=(body,digest):raise ValueError("readback")
        p=checked_projection(*row,day)
    return dict(status="SIGNAL_PROJECTION_READY",day=day,rows=len(p["rows"]),eligible_count=p["eligible_count"],sha256=digest,orders_enabled=False)

def test():
    self_test()
    d="20261203"
    r=dict(day=d,code="000001",core=True,turnover_log=10.,atr_pct=.03,compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.2)
    b,h=build(d,[r],"a"*64,{"000001":"KOSPI"})
    assert checked_projection(b,h,d)["rows"]==[dict(symbol="000001.KS",signals=["atr","energy","pro"])]
    b,h=build(d,[],"a"*64,{})
    assert checked_projection(b,h,d)["rows"]==[]
    print("SIGNAL_PROJECTION_SYNTHETIC_OK")

if __name__=="__main__":
    import sys
    if sys.argv[1:]==["--test"]:test()
    else:
        try:print(json.dumps(publish(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:print("SIGNAL_PROJECTION_BLOCKED",type(e).__name__);raise SystemExit(1) from None
