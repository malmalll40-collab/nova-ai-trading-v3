"""Scheduled append-only shadow study of new verified snapshots.
No formal prospective evidence, no orders, no operational ranking changes.
"""
import json,os,hashlib
from datetime import date,datetime
import pandas as pd
from research_energy_pro.cloud_runner import conn,identity,verify_snapshot,EXPECTED,KST
from research_energy_pro.historical_replay import load,top_pools,selections
from research_energy_pro.self_learning import prepare,fits,training_ready,FEATURES,H
from research_energy_pro.contextual_comparison import contexts
from research_energy_pro.nested_learning import INNER,base_codes,fit_scores,choose,passes
from research_energy_pro.parallel_registry import append,canonical,digest
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.manual_outcome import outcome
VERSION="V3-SHADOW-20261202"

def prefix(now,available):
    if now.date().isoformat()>"2026-12-31":return [],"CALENDAR_REVIEW_REQUIRED"
    due=[d for d in EXPECTED if d<=now.strftime("%Y%m%d")]
    result=[]
    for d in due:
        if d not in available:break
        result.append(d)
    if any(d in available for d in due[len(result)+1:]):return [],"SNAPSHOT_GAP"
    return result,"READY" if result and result[-1]>"20261130" else "NO_NEW_VERIFIED_SESSION"

def policy_for(pool,labels,days,selected,ctx,markets):
    i=len(days)-1; stop=i-H; inner_start=max(0,stop-INNER)
    inner=days[inner_start:stop]
    train=pool[pool.day.isin(days[:max(0,inner_start-H)])&pool.known&pool.finite]
    outer=pool[pool.day.isin(days[:stop])&pool.known&pool.finite]
    day=days[-1];base=base_codes(day,selected,ctx,markets)["pro_first_up"]
    p=None;details={"status":"INSUFFICIENT_TRAINING"};scores={}
    if training_ready(train) and training_ready(outer):
        iq=pool[pool.day.isin(inner)&pool.finite]
        ss=fit_scores(train,iq,FEATURES,fits)
        ib={d:base_codes(d,selected,ctx,markets)["pro_first_up"] for d in inner}
        p,details=choose(inner,ib,labels,ss)
        if p is not None:scores=fit_scores(outer,pool[pool.day.eq(day)&pool.finite],FEATURES,fits)
    chosen=[c for c in base if passes(scores,day,c,p)]
    def rows(codes):
        return [dict(code=c,market=markets[day,c]) for c in codes]
    return dict(base=rows(base),chosen=rows(chosen),mode="LEARNED_FILTER" if p else "BASELINE_FALLBACK",
        policy=p,inner_status=details["status"],train_rows=len(outer),
        train_digest=hashlib.sha256(outer[["day","code",*FEATURES,"clean","adverse"]].to_csv(index=False,float_format="%.17g").encode()).hexdigest(),
        last_permitted_outcome=days[i-1])

def run(dsn):
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research")
        now=c.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(KST)
        available={d.strftime("%Y%m%d"):h for d,h in c.execute("SELECT day,digest FROM nova_volume_stage.snapshot WHERE day>='2026-11-30' AND day<='2026-12-30'").fetchall()}
        extra,state=prefix(now,available)
        if state!="READY":return dict(status=state,orders_enabled=False)
        stocks=[];indices=[];proof=[]
        for d in extra:
            iso=date.fromisoformat(d).isoformat()
            s=c.execute("SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code",(iso,)).fetchall()
            ix=c.execute("SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market",(iso,)).fetchall()
            a,b=verify_snapshot(d,available[d],s,ix);stocks.extend(a);indices.extend(b)
            proof.append([d,available[d]])
    key=extra[-1]+":"+digest(canonical([VERSION,proof]))
    with conn(dsn,"neondb") as c:
        identity(c,"neondb")
        if c.execute("SELECT 1 FROM nova_ai_pro_v3.shadow WHERE id=%s",(key,)).fetchone():
            return dict(status="ALREADY_RECORDED",day=extra[-1],orders_enabled=False)
        previous=c.execute("SELECT id,body,sha256,created_at FROM nova_ai_pro_v3.shadow ORDER BY created_at,id LIMIT 200").fetchall()
    raw,ix,days=load(dsn)
    raw=pd.concat([raw,pd.DataFrame(stocks)],ignore_index=True)
    ix=pd.concat([ix,pd.DataFrame(indices).assign(close=lambda x:x.close.astype(float))],ignore_index=True)
    days=days+extra
    if raw.duplicated(["BAS_DD","ISU_CD"]).any() or sorted(raw.BAS_DD.unique())!=days or ix.duplicated(["day","market"]).any():
        raise ValueError("source continuity")
    top,_=top_pools(raw,ix,days)
    s=selections(top,days);evaluation=days[144:];ctx={d:contexts(ix,days,d) for d in evaluation}
    pool,labels,markets=prepare(raw,top[top.day.isin(evaluation)],days,s,ctx)
    policy=policy_for(pool,labels,evaluation,s,ctx,markets)
    # Report matured results only from actual previously persisted observations.
    # A timestamp after the next configured session's 08:00 is late, not forward evidence.
    by_day={}
    for key0,body,h,created in previous:
        if digest(body)!=h:raise ValueError("registry digest")
        p=json.loads(body);d=p["day"]
        if p["kind"]!="UNANCHORED_SHADOW_OBSERVATION" or p["version"]!=VERSION or d not in extra or d in by_day:continue
        by_day[d]=(p,created.astimezone(KST))
    wanted={r["code"] for p,_ in by_day.values() for r in p["base"]+p["chosen"]}
    subset=raw[raw.ISU_CD.isin(wanted)]
    stocks_by={d:q.to_dict("records") for d,q in subset.groupby("BAS_DD",sort=False)}
    bars=bar_map({d:stocks_by.get(d,[]) for d in days},days,wanted)
    tracking=dict(recorded_sessions=len(by_day),mature_sessions=0,timely_sessions=0,late_sessions=0,
        base=dict(mature=0,clean=0,adverse=0,unknown=0),chosen=dict(mature=0,clean=0,adverse=0,unknown=0))
    for d,(p,created) in by_day.items():
        i=days.index(d)
        if i+1<len(days):
            deadline=datetime.combine(date.fromisoformat(days[i+1]),datetime.min.time(),tzinfo=KST).replace(hour=8)
            tracking["timely_sessions" if created<deadline else "late_sessions"]+=1
        if i+H>=len(days):continue
        tracking["mature_sessions"]+=1
        for lane in ("base","chosen"):
            for r in p[lane]:
                o=outcome(d,r["code"],days,bars,H,60);m=tracking[lane]
                m["mature"]+=1;m["clean"]+=int(o.get("clean",False))
                m["unknown"]+=int(o["state"]=="UNKNOWN")
                m["adverse"]+=int(o.get("adverse",o["state"]=="UNKNOWN"))
    payload=dict(kind="UNANCHORED_SHADOW_OBSERVATION",version=VERSION,day=extra[-1],source_digest=key.split(":")[1],
        **policy,tracking=tracking,calendar_verified=False,inventory_verified=False,
        prospective_receipt=False,independent_holdout=False,orders_enabled=False,strategy_adoption="HOLD")
    h=append(dsn,"shadow",key,payload)
    return dict(status="SHADOW_READBACK_OK",day=extra[-1],base_count=len(policy["base"]),chosen_count=len(policy["chosen"]),
        mode=policy["mode"],train_rows=policy["train_rows"],tracking=tracking,sha256=h,orders_enabled=False)

def self_test():
    now=datetime(2026,12,3,7,tzinfo=KST)
    assert prefix(now,{"20261130","20261201"})==(["20261130","20261201"],"READY")
    assert prefix(now,{"20261130","20261202"})==([],"SNAPSHOT_GAP")
    assert prefix(datetime(2027,1,1,tzinfo=KST),set())==([],"CALENDAR_REVIEW_REQUIRED")
    assert prefix(now,{"20261130"})==(["20261130"],"NO_NEW_VERIFIED_SESSION")
    print("SHADOW_CONTINUITY_SYNTHETIC_OK")
if __name__=="__main__":
    import sys
    if "--self-test" in sys.argv:self_test()
    else:
        try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:print("SHADOW_BLOCKED:",type(e).__name__);raise SystemExit(1) from None
