"""One immutable private projection for authenticated historical PRO explanations.
Never exports individual data to Actions artifacts or logs. No live signals.
"""
import argparse,hashlib,json,os
from research_energy_pro.historical_replay import load,top_pools,selections,historical_rows,PARITY,CUTOFF
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.signal_explanation import trace,H,PATTERNS
from research_energy_pro.cloud_runner import conn,identity
from research_energy_pro.selector import canonical
from nova_energy_research import PRO_COUNT,PRO_CHECKSUM

ID="PRO-EXPLANATION-20261127-V1"
TABLE="nova_ai_pro_v3.explanation_v1"
FEE=60

def build(days,features,rows,markets,expected_count=PRO_COUNT,expected_hash=PRO_CHECKSUM):
    t=trace(days,features,rows)
    entries=[]
    for d in days:
        for c,e in t[d].items():
            m=markets[(d,c)]
            if m not in ("KOSPI","KOSDAQ") or len(c)!=6 or not c.isascii() or not c.isdigit():raise ValueError("market/symbol")
            symbol=c+(".KS" if m=="KOSPI" else ".KQ")
            entries.append(dict(day=d,symbol=symbol,**e))
    entries.sort(key=lambda r:(r["day"],r["symbol"]))
    keys=[r["day"]+","+r["symbol"] for r in entries]
    if len(keys)!=expected_count or len(set(keys))!=expected_count or hashlib.sha256("\n".join(keys).encode("ascii")).hexdigest()!=expected_hash:
        raise ValueError("frozen PRO identity")
    return dict(id=ID,cutoff=CUTOFF,kind="HISTORICAL_RESEARCH_ONLY",orders_enabled=False,
        decision_changed=False,stock_probability_available=False,price_verified=False,
        independent_holdout=False,fee_bps_per_side=FEE,horizon=H,pro_checksum=expected_hash,entries=entries)

def publish(dsn):
    raw,ix,days=load(dsn);top,eligible=top_pools(raw,ix,days);s=selections(top,days)
    parity=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for k in ("atr","energy","pro","exploratory_pair","missing_pro_features"):parity[k]=sum(len(v[k]) for v in s.values())
    if parity!=PARITY:raise ValueError("baseline parity")
    bars=historical_rows(raw,s,days);ds=days[144:]
    wanted={(d,c) for d in ds for c in s[d]["pro"]}
    fmap={(r["day"],r["code"]):r for r in top.to_dict("records") if (r["day"],r["code"]) in wanted}
    markets={(d,c):m for d,c,m in raw[raw.ISU_CD.isin({c for _,c in wanted})][["BAS_DD","ISU_CD","market"]].itertuples(index=False,name=None) if (d,c) in wanted}
    if set(fmap)!=wanted or set(markets)!=wanted:raise ValueError("source parity")
    features={d:{c:fmap[(d,c)] for c in s[d]["pro"]} for d in ds}
    rows={d:{c:outcome(d,c,days,bars,H,FEE) for c in s[d]["pro"]} for d in ds}
    p=build(ds,features,rows,markets)
    body=canonical(p);h=hashlib.sha256(body.encode()).hexdigest()
    if not 0<len(body.encode())<=262144:raise ValueError("projection size")
    with conn(dsn,"neondb") as c:
        identity(c,"neondb",False)
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",(ID,))
        c.execute(f"INSERT INTO {TABLE}(id,body,sha256) VALUES(%s,%s,%s) ON CONFLICT(id) DO NOTHING",(ID,body,h))
        if c.execute(f"SELECT body,sha256 FROM {TABLE} WHERE id=%s",(ID,)).fetchone()!=(body,h):raise ValueError("immutable conflict")
    with conn(dsn,"neondb") as c:
        identity(c,"neondb")
        if c.execute(f"SELECT body,sha256 FROM {TABLE} WHERE id=%s",(ID,)).fetchone()!=(body,h):raise ValueError("readback")
    return dict(status="PRIVATE_PRO_EXPLANATIONS_READY",rows=len(p["entries"]),sha256=h,orders_enabled=False,live_adoption=False)

def self_test():
    d="20261127";c="000001"
    f=dict(day=d,code=c,core=True,atr_pct=.03,compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.2)
    h=hashlib.sha256((d+","+c+".KS").encode()).hexdigest()
    p=build([d],{d:{c:f}},{d:{c:dict(state="PENDING")}}, {(d,c):"KOSPI"},1,h)
    e=p["entries"][0]
    assert e["pattern"]==PATTERNS[-1] and e["stock_probability"] is None and e["pattern_evidence"]["status"]=="INSUFFICIENT"
    assert "outcome" not in e and p["orders_enabled"] is False
    try:build([d],{d:{c:f}},{d:{c:dict(state="PENDING")}}, {(d,c):"KOSDAQ"},1,h)
    except ValueError:pass
    else:raise AssertionError("identity mismatch")
    print("PRIVATE_PRO_PROJECTION_SYNTHETIC_OK")

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--publish",action="store_true");v=a.parse_args()
    if not v.publish:self_test()
    else:
        try:print(json.dumps(publish(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:print("PRIVATE_PRO_PROJECTION_BLOCKED",type(e).__name__);raise SystemExit(1) from None
