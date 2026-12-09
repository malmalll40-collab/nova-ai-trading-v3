"""Frozen candidate-only forward protocol, independent of production signals.
No provider, database, scheduler, orders or retrospective observation.
Caller must independently verify official archive, calendar and actual clock.
"""
from datetime import date
import hashlib,json
import math
import pandas as pd
from nova_signal_evolution_batch import features,outcome,H
from nova_atr_forward_contract import verify_panel
from krx_publication import local,latest_published

ANCHOR=date(2026,12,11)
POLICY=dict(version="NOVA_EVOLUTION_FORWARD_V1",first_entry=ANCHOR.isoformat(),
            step_sessions=5,horizon=H,cost_bps_per_side=30,
            arms=["breakout_next_open","breakout_limit_half_atr","side_release_next_open"],
            warmup=66,panel="ATR_FORWARD_V1_FIXED_400_PER_MARKET",
            signal_authorized=False,orders_enabled=False)
def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
POLICY_SHA=digest(POLICY)
def valid_hash(h):
    return isinstance(h,str) and len(h)==64 and all(c in "0123456789abcdef" for c in h)
def receipt_hash(q):
    return digest({k:v for k,v in q.items() if k!="receipt_sha256"})
def days_checked(sessions):
    ds=list(sessions)
    if not ds or any(type(x) is not date for x in ds) or ds!=sorted(set(ds)) or ANCHOR not in ds:raise ValueError("CALENDAR")
    return ds
def prefix_hash(g):
    return digest([[str(r[0]),*map(float,r[1:])] for r in g[["day","open","high","low","close","vol"]].itertuples(index=False,name=None)])
def scope(g,days,code):
    if len(g)<66 or not g.index.is_unique or g.code.nunique()!=1 or str(g.code.iloc[0])!=code:raise ValueError("SEGMENT")
    actual=list(g.day)
    if actual!=days[-len(g):] or len(g)>len(days):raise ValueError("CONTINUITY")
    a=g[["open","high","low","close","vol"]].astype(float)
    import numpy as np
    if not np.isfinite(a.to_numpy()).all() or not a.gt(0).all().all() or not (a.low<=a[["open","close"]].min(axis=1)).all() or not (a.high>=a[["open","close"]].max(axis=1)).all():raise ValueError("OHLCV")
def observe(g,idx,sessions,now,next_open,market,allowed_codes,archive_sha):
    ds=days_checked(sessions)
    if now.utcoffset() is None or next_open.utcoffset() is None:raise ValueError("CLOCK")
    now=local(now);op=local(next_open)
    verify_panel(market,allowed_codes)
    if not valid_hash(archive_sha):raise ValueError("ARCHIVE_DIGEST")
    if now.date()!=op.date() or now>=op or op.date() not in ds:raise ValueError("OBSERVATION_WINDOW")
    j=ds.index(op.date());anchor=ds.index(ANCHOR)
    if j<=0 or j<anchor or (j-anchor)%POLICY["step_sessions"]:raise ValueError("ANCHOR")
    if latest_published(now,ds)!=ds[j-1]:raise ValueError("PUBLICATION")
    days=[x.strftime("%Y%m%d") for x in ds[:j]]
    if g.empty:raise ValueError("SEGMENT")
    code=str(g.code.iloc[0])
    if code not in allowed_codes:raise ValueError("PANEL_CODE")
    scope(g,days,code)
    if any(d not in idx or not math.isfinite(float(idx[d])) or float(idx[d])<=0 for d in g.day):raise ValueError("INDEX_SCOPE")
    # Never expose future index rows or bars to the candidate generator.
    masks,state,atr,_=features(g,{d:idx[d] for d in g.day})
    i=len(g)-1;arms=[]
    if bool(masks.breakout.iloc[i]):arms.extend(["breakout_next_open","breakout_limit_half_atr"])
    if bool(masks.side_release.iloc[i]):arms.append("side_release_next_open")
    q=dict(policy_sha256=POLICY_SHA,archive_sha256=archive_sha,market=market,code=code,
           signal_day=days[-1],entry_day=op.date().strftime("%Y%m%d"),observed_at=now.isoformat(),
           next_open_at=op.isoformat(),close=float(g.close.iloc[i]),atr=float(atr.iloc[i]),
           regime=str(state.iloc[i]),arms=arms,prefix_rows=len(g),prefix_sha256=prefix_hash(g),signal_authorized=False,orders_enabled=False,
           caller_clock_and_archive_verified_here=False)
    if not math.isfinite(q["atr"]) or q["atr"]<=0:raise ValueError("ATR")
    return dict(q,receipt_sha256=receipt_hash(q))
def settle(receipt,g,sessions,now,settlement_archive_sha):
    ds=days_checked(sessions)
    if now.utcoffset() is None:raise ValueError("CLOCK")
    now=local(now)
    if receipt.get("policy_sha256")!=POLICY_SHA or receipt.get("receipt_sha256")!=receipt_hash(receipt) or not valid_hash(settlement_archive_sha):raise ValueError("RECEIPT")
    if receipt.get("signal_authorized") is not False or receipt.get("orders_enabled") is not False:raise ValueError("SCOPE")
    j=ds.index(date.fromisoformat(receipt["entry_day"]))
    if j+H-1>=len(ds):raise ValueError("CALENDAR_SHORT")
    end=ds[j+H-1];published=latest_published(now,ds)
    if published is None or published<end:raise ValueError("NOT_MATURE")
    days=[d.strftime("%Y%m%d") for d in ds[:j+H]]
    if receipt["signal_day"]!=days[-H-1]:raise ValueError("SIGNAL_DAY")
    if g.empty or list(g.day)!=days[-len(g):] or len(g)<H+receipt["prefix_rows"]:
        return dict(state="UNKNOWN_CONTINUITY",receipt_sha256=receipt["receipt_sha256"],settlement_archive_sha256=settlement_archive_sha,results=[dict(arm=arm,status="unknown",net_pct=None) for arm in receipt["arms"]],signal_authorized=False,orders_enabled=False)
    scope(g,days,receipt["code"])
    i=len(g)-H-1
    if float(g.close.iloc[i])!=receipt["close"] or prefix_hash(g.iloc[i+1-receipt["prefix_rows"]:i+1])!=receipt["prefix_sha256"]:raise ValueError("ANCHOR_CHANGED")
    results=[]
    for arm in receipt["arms"]:
        if arm not in POLICY["arms"]:raise ValueError("ARM")
        status,net=outcome(g,i,receipt["atr"],receipt["regime"],"limit_half_atr" if arm=="breakout_limit_half_atr" else "next_open")
        results.append(dict(arm=arm,status=status,net_pct=net))
    return dict(state="RESEARCH_SETTLED",receipt_sha256=receipt["receipt_sha256"],settlement_archive_sha256=settlement_archive_sha,results=results,signal_authorized=False,orders_enabled=False)
