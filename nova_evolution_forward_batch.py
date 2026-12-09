"""Offline full-panel observation batch; caller supplies verified source.
No automatic storage or collection. Missing history is explicit, not a signal.
"""
from datetime import date,datetime
import math
import nova_evolution_forward_contract as f
from nova_atr_forward_contract import verify_panel,PANEL_SHA,STOCK_SHA
from nova_atr_reversal_research import segments
from krx_publication import local,latest_published
MAX_BYTES=2097152

def prepare(frames,index,sessions,now,opening,chosen,source_days):
    ds=f.days_checked(sessions)
    if now.utcoffset() is None or opening.utcoffset() is None:raise ValueError("CLOCK")
    now=local(now);opening=local(opening)
    if opening.date()!=now.date() or now>=opening or opening.date() not in ds:raise ValueError("WINDOW")
    j=ds.index(opening.date());anchor=ds.index(f.ANCHOR)
    if j<=0 or j<anchor or (j-anchor)%f.POLICY["step_sessions"]:raise ValueError("ANCHOR")
    if latest_published(now,ds)!=ds[j-1]:raise ValueError("PUBLICATION")
    days=[d.strftime("%Y%m%d") for d in ds[:j]]
    expected=[d for d in days if d>"20261125"]
    if [x[0] for x in source_days]!=expected or any(len(x)!=2 or not f.valid_hash(x[1]) for x in source_days):raise ValueError("SOURCE_DAYS")
    if any(set(x)!=set(PANEL_SHA) for x in (frames,index,chosen)):raise ValueError("MARKETS")
    archive=f.digest(dict(history=STOCK_SHA,days=source_days))
    reports={}
    for m in PANEL_SHA:
        verify_panel(m,chosen[m])
        q=frames[m];allowed=set(chosen[m])
        if not q.code.isin(allowed).all() or not q.day.isin(days).all() or q.duplicated(["code","day"]).any():raise ValueError("SOURCE_SCOPE")
        if set(index[m])!=set(days) or any(not math.isfinite(float(v)) or float(v)<=0 for v in index[m].values()):raise ValueError("INDEX_SCOPE")
        rows={}
        for g in segments(q,days):
            if len(g)<66 or g.day.iloc[-1]!=days[-1]:continue
            code=str(g.code.iloc[0])
            if code in rows:raise ValueError("DUPLICATE_SEGMENT")
            rows[code]=f.observe(g,index[m],ds,now,opening,m,chosen[m],archive)
        reports[m]=dict(receipts=[rows[k] for k in sorted(rows)],unavailable=sorted(allowed-set(rows)),panel_count=len(allowed))
    return dict(state="EVOLUTION_PREPARED_RESEARCH_ONLY",policy_sha256=f.POLICY_SHA,
                archive_sha256=archive,source_days=source_days,prepared_at=now.isoformat(),
                entry_open=opening.isoformat(),entry_day=opening.date().isoformat(),asof=ds[j-1].isoformat(),
                reports=reports,signal_authorized=False,orders_enabled=False,
                independent_observation_verified=False)

def validate(report):
    if report.get("state")!="EVOLUTION_PREPARED_RESEARCH_ONLY" or report.get("policy_sha256")!=f.POLICY_SHA or any(report.get(k) is not False for k in ("signal_authorized","orders_enabled","independent_observation_verified")):raise ValueError("POLICY")
    now=datetime.fromisoformat(report["prepared_at"]);op=datetime.fromisoformat(report["entry_open"])
    if now.utcoffset() is None or op.utcoffset() is None:raise ValueError("CLOCK")
    now=local(now);op=local(op)
    if now>=op or now.date()!=op.date() or op.date()<f.ANCHOR or report["entry_day"]!=op.date().isoformat() or date.fromisoformat(report["asof"])>=op.date():raise ValueError("DATE")
    days=report["source_days"]
    if not days or [x[0] for x in days]!=sorted(set(x[0] for x in days)) or days[-1][0]!=report["asof"].replace("-","") or any(len(x)!=2 or not f.valid_hash(x[1]) for x in days) or report["archive_sha256"]!=f.digest(dict(history=STOCK_SHA,days=days)):raise ValueError("SOURCE")
    if set(report["reports"])!=set(PANEL_SHA):raise ValueError("MARKETS")
    for m,q in report["reports"].items():
        rows=q["receipts"];missing=q["unavailable"];codes=[x["code"] for x in rows]
        if codes!=sorted(set(codes)) or missing!=sorted(set(missing)) or set(codes)&set(missing) or q["panel_count"]!=len(codes)+len(missing):raise ValueError("COVERAGE")
        verify_panel(m,codes+missing)
        for x in rows:
            arms=x["arms"]
            if arms!=[a for a in f.POLICY["arms"] if a in arms] or (("breakout_next_open" in arms)!=("breakout_limit_half_atr" in arms)):raise ValueError("ARMS")
            if x["receipt_sha256"]!=f.receipt_hash(x) or x["policy_sha256"]!=f.POLICY_SHA or x["market"]!=m or x["archive_sha256"]!=report["archive_sha256"] or x["signal_day"]!=report["asof"].replace("-","") or x["entry_day"]!=report["entry_day"].replace("-","") or x["observed_at"]!=report["prepared_at"] or x["next_open_at"]!=report["entry_open"] or not f.valid_hash(x["prefix_sha256"]) or type(x["prefix_rows"]) is not int or x["prefix_rows"]<66 or not all(math.isfinite(float(x[k])) and float(x[k])>0 for k in ("close","atr")) or any(x.get(k) is not False for k in ("signal_authorized","orders_enabled","caller_clock_and_archive_verified_here")):raise ValueError("RECEIPT")
    import json,hashlib
    packed=json.dumps(report,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    if not 0<len(packed)<=MAX_BYTES:raise ValueError("SIZE")
    return now,op,packed,hashlib.sha256(packed).hexdigest()
