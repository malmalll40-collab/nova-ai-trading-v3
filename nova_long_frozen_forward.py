"""Frozen long-model candidate kernel and draft preopen commitments.

No scheduler, provider calls, database writes or authority. The caller must
authenticate the full source prefix and independently timestamp the draft.
"""
import hashlib
import hmac
import json
import re
from datetime import date, datetime
from pathlib import Path
import numpy as np
import pandas as pd
import nova_adaptive_multifactor_v1 as v1
import nova_adaptive_multifactor_v2 as v2

MANIFEST_BLOB="dd215bca12bbdb197b0351ba12fd94b9383039cf"
FIRST="20261221"
ARMS=("expanding_down_only","expanding_all_regimes","momentum20","cash")
SAFETY=dict(v1.SAFE,approval="HOLD",external_provenance_verified=False)

def need(ok,reason): v1.need(ok,reason)

def manifest(path=None):
    path=Path(path) if path is not None else Path(__file__).with_name("research_long_frozen_forward_v1.json")
    raw=path.read_bytes()
    blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    need(blob==MANIFEST_BLOB,"FROZEN_MANIFEST_CHANGED")
    q=json.loads(raw)
    need(q["first_decision"]==FIRST and q["training_end"]=="20261125","FROZEN_DATES")
    need(q["features"]==list(v1.FEATURES) and set(q["models"])==set(v1.MARKETS),"FROZEN_FEATURES")
    need(q["base_cost_bps_side"]==v1.BASE_COST and q["stress_cost_bps_side"]==v1.STRESS_COST,"FROZEN_COSTS")
    for m in q["models"].values():
        for k in ("center","scale","beta","prob"):
            x=np.asarray(m[k],dtype=float)
            need(x.shape==(len(v1.FEATURES),) and np.isfinite(x).all(),"MODEL_VECTOR")
        need(min(m["scale"])>0 and np.isfinite(m["intercept"]) and 0<=m["prior"]<=1,"MODEL_SCALAR")
        need(m["latest_outcome_day"]<=q["training_end"],"MODEL_MATURITY")
    return q,hashlib.sha256(raw).hexdigest()

def panel_digest(panel):
    need(set(panel)==set(v1.MARKETS),"PANEL_MARKETS")
    for m in v1.MARKETS:
        codes=panel[m]
        need(len(codes)==len(set(codes))==100 and all(isinstance(c,str) and re.fullmatch(r"[0-9A-Z]{6}",c) for c in codes),"PANEL_MEMBERS")
    return hashlib.sha256("\n".join(f"{m}:{c}" for m in v1.MARKETS for c in sorted(panel[m])).encode()).hexdigest()

def select_market(rows,model,regime):
    """Input only decision-close features. No labels enter the predictor."""
    need(regime in "ADSV" and len(regime)==1,"REGIME")
    need(not rows.code.duplicated().any(),"DUPLICATE")
    q=rows[["code",*v1.FEATURES]].copy()
    need(np.isfinite(q[list(v1.FEATURES)]).all().all(),"FEATURES")
    picks={a:None for a in ARMS}
    if q.empty:
        return picks
    model={**model,**{k:np.asarray(model[k],dtype=float) for k in ("center","scale","beta","prob")}}
    q["prediction"],q["proxy"]=v1.predict(model,q)
    p=v2.choose(q,"prediction","proxy")
    baseline=v2.choose(q,"ret20")
    picks["momentum20"]=None if baseline is None else str(baseline.code)
    if p is not None:
        picks["expanding_all_regimes"]=str(p.code)
        if regime=="D": picks["expanding_down_only"]=str(p.code)
    return picks

def select_prefix(frames,index,days,panel):
    """Rebuild features from complete verified prefix ending on decision."""
    q,_=manifest()
    need(panel_digest(panel)==q["fixed_panel_sha256"],"PANEL_HASH")
    need(days==sorted(set(days)) and len(days)>=2450 and days[0]=="20161128" and days[2449]=="20261125" and days[-1]>=FIRST,"PREFIX_CALENDAR")
    need(set(frames)==set(index)==set(v1.MARKETS),"SOURCE_MARKETS")
    for m in v1.MARKETS:
        f=frames[m]
        need(set(f.code)<=set(panel[m]) and set(f.code)==set(panel[m]),"PANEL_SCOPE")
        need(f.day.isin(days).all() and not f.duplicated(["day","code"]).any(),"STOCK_SCOPE")
        need(f.day.eq(days[-1]).any(),"DECISION_STOCK_MISSING")
        need(set(index[m])==set(days),"INDEX_SCOPE")
    rows=v1.build_panel(frames,index,days)
    result={}
    for m in v1.MARKETS:
        ix=pd.Series(index[m],index=days,dtype=float)
        prior=ix.shift(1)
        ret=float((prior/prior.shift(20)-1).iloc[-1])
        vol=float(prior.pct_change(fill_method=None).rolling(20).std(ddof=0).iloc[-1])
        need(np.isfinite(ret) and np.isfinite(vol),"REGIME_CONTEXT")
        regime="V" if vol>.04 else "A" if ret>.03 else "D" if ret<-.03 else "S"
        x=rows.loc[rows.market.eq(m)&rows.day.eq(days[-1])]
        need(x.regime.eq(regime).all(),"REGIME_MISMATCH")
        result[m]=dict(regime=regime,eligible=len(x),picks=select_market(x,q["models"][m],regime))
    return result

def valid_day(x):
    return isinstance(x,str) and re.fullmatch("[0-9]{8}",x) is not None and date.fromisoformat(x).strftime("%Y%m%d")==x

def draft(selections,decision,entry,opening,created,source_sha,key,run_id,official_days):
    """Commit selections without exporting symbols. Not external proof."""
    _,mh=manifest()
    need(valid_day(decision) and valid_day(entry) and FIRST<=decision<entry,"DATE")
    need(official_days==sorted(set(official_days)) and all(valid_day(x) for x in official_days),"CALENDAR")
    need(decision in official_days and official_days.index(decision)+1<len(official_days) and official_days[official_days.index(decision)+1]==entry,"NEXT_SESSION")
    need(isinstance(key,bytes) and len(key)==32 and type(run_id) is int and run_id>0,"IDENTITY")
    need(isinstance(source_sha,str) and re.fullmatch("[0-9a-f]{64}",source_sha) is not None,"SOURCE_SHA")
    from zoneinfo import ZoneInfo
    kst=ZoneInfo("Asia/Seoul")
    op=datetime.fromisoformat(opening); now=datetime.fromisoformat(created)
    need(op.tzinfo is not None and now.tzinfo is not None and now<op and op.astimezone(kst).strftime("%Y%m%d")==entry and now.astimezone(kst).strftime("%Y%m%d")==entry,"PREOPEN")
    need(set(selections)==set(v1.MARKETS),"MARKETS")
    for x in selections.values():
        need(set(x)=={"regime","eligible","picks"} and x["regime"] in ("A","D","S","V") and type(x["eligible"]) is int and 0<=x["eligible"]<=100 and set(x["picks"])==set(ARMS),"SELECTION")
        p=x["picks"]
        need(p["cash"] is None and (p["expanding_down_only"]==p["expanding_all_regimes"] if x["regime"]=="D" else p["expanding_down_only"] is None),"PRIMARY")
        need(all(c is None or (isinstance(c,str) and re.fullmatch("[0-9A-Z]{6}",c)) for c in p.values()),"SYMBOL")
        need((x["eligible"]==0)==(p["momentum20"] is None),"ELIGIBILITY")
        need(x["eligible"]>0 or all(c is None for c in p.values()),"EMPTY")
    meta=dict(manifest_sha256=mh,source_sha256=source_sha,decision_day=decision,entry_day=entry,opening=opening,created=created,run_id=run_id)
    body=json.dumps(dict(meta=meta,selections=selections),sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    return dict(meta,state="LONG_FORWARD_PREOPEN_DRAFT",commitment_hmac_sha256=hmac.new(key,body,hashlib.sha256).hexdigest(),
                counts={m:dict(regime=x["regime"],eligible=x["eligible"],selected={a:c is not None for a,c in x["picks"].items()}) for m,x in selections.items()},**SAFETY)
