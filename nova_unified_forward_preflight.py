"""Read-only historical source preflight, never an observation or receipt."""
import json,os,time
from datetime import datetime
import pandas as pd
import nova_unified_forward_cloud as c
import nova_unified_signal_forward as f
from research_energy_pro.pps_historical import feature_panel,selection_rows

def reference(raw,idx,days):
    d=days[-1]
    regime=f.orig.regimes(idx,days)["KOSPI"][d]
    if regime not in ("A","D"):return []
    chosen=set(f.orig.fixed_panel(raw.loc[raw.market.eq("KOSPI")&raw.BAS_DD.eq(days[0]),"ISU_CD"]))
    f.orig.verify_panel("KOSPI",chosen)
    base=selection_rows(raw,idx,days)
    core=set(base.loc[base.day.eq(d)&base.core,"code"])
    ready=feature_panel(raw,days)
    ready=ready.loc[ready.day.eq(d)&f.native.ready_features(ready)].set_index("code")
    # Use full panel history calculation rather than latest-row capture path.
    sub=raw.loc[raw.market.eq("KOSPI")&raw.ISU_CD.isin(chosen),f.cd.COLS].rename(columns=dict(zip(f.cd.COLS,f.cd.NAMES)))
    parts=[f.cd.features(g) for g in f.cd.segments(sub,days)]
    if not parts:return []
    panel=pd.concat(parts,ignore_index=True)
    peer=panel.groupby("day").ret5
    panel["strength"]=peer.rank(pct=True).ge(.8)&peer.transform("count").ge(30)
    panel=panel.loc[panel.day.eq(d)&panel.safe&panel.code.isin(set(ready.index)&set(base.loc[base.day.eq(d),"code"]))]
    rule="core_pps_up" if regime=="A" else "relative_turn_down"
    if regime=="A":
        hits={code for code in panel.code if code in core and f.flags(ready.loc[code].to_dict())["core_pps"] is True}
    else:
        hits=set(panel.loc[f.cd.masks(panel)["relative_turn"],"code"])
    return sorted((rule,str(code),bool(code in hits)) for code in panel.code)

def evaluate(raw,idx,days,source_sha,load_seconds,*,select=f.candidate_rows,compare=reference,clock=time.monotonic):
    f.calendar(days)
    f.need(days[-1]<f.FIRST,"HISTORICAL_ONLY")
    regimes=f.orig.regimes(idx,days)["KOSPI"]
    diagnostics=[]
    for g in ("A","D"):
        eligible=[d for d in days[144:] if regimes[d]==g]
        if not eligible:
            diagnostics.append(dict(regime=g,state="NO_REGIME_SAMPLE"));continue
        d=eligible[-1];prefix=days[:days.index(d)+1]
        stocks=raw.loc[raw.BAS_DD.le(d)];indices=idx.loc[idx.day.le(d)]
        start=clock();rows=select(stocks,indices,prefix);seconds=clock()-start
        f.check_rows(rows)
        start=clock();expected=compare(stocks,indices,prefix);parity_seconds=clock()-start
        f.need(rows==expected,"MEMBERSHIP_PARITY")
        diagnostics.append(dict(regime=g,day=d,baseline=len(rows),candidate=sum(r[2] for r in rows),
            feature_seconds=round(seconds,3),reference_seconds=round(parity_seconds,3),
            capture_load_plus_feature_seconds=round(load_seconds+seconds,3),parity=True,
            state="HISTORICAL_PARITY_OK"))
    ready=all(x["state"]=="HISTORICAL_PARITY_OK" and x["baseline"]>0 and x["capture_load_plus_feature_seconds"]<=900 for x in diagnostics)
    return dict(state="HISTORICAL_PREFLIGHT_OK" if ready else "HISTORICAL_PREFLIGHT_HOLD",
        source_day=days[-1],source_sha256=source_sha,raw_rows=len(raw),sessions=len(days),load_seconds=round(load_seconds,3),
        diagnostics=diagnostics,prospective_receipt=False,independent_performance_verified=False,
        official_inventory_verified=False,**c.SAFETY)

def run(env,*,read=c.read_prefix):
    f.need(env.get("GITHUB_REPOSITORY")==c.REPO and env.get("GITHUB_REF")=="refs/heads/main" and env.get("GITHUB_RUN_ATTEMPT")=="1" and env.get("GITHUB_EVENT_NAME")=="workflow_dispatch","TRUSTED_MAIN")
    c.check_head(env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"],env["GITHUB_SHA"])
    c.key(env)
    now=datetime.now(f.KST);day="20261209"
    start=time.monotonic();raw,idx,days,h=read(env["NOVA_VOLUME_RESEARCH_DSN"],day,now)
    return evaluate(raw,idx,days,h,time.monotonic()-start)

if __name__=="__main__":
    try:
        q=run(os.environ);print("UNIFIED_HISTORICAL_PREFLIGHT",json.dumps(q,allow_nan=False),flush=True)
        if q["state"]!="HISTORICAL_PREFLIGHT_OK":raise SystemExit(1)
    except Exception as exc:
        print("UNIFIED_HISTORICAL_PREFLIGHT_BLOCKED",json.dumps(dict(error_type=type(exc).__name__,**c.SAFETY)),flush=True)
        raise SystemExit(1) from None
