"""Pre-open RRE commitment, separate from frozen future-window replay.

Public repo: only keyed commitments, never stock codes or unkeyed lists.
A receipt is a draft until external GitHub run/artifact time is checked.
No DB writes, provider calls, orders, ranking or automatic promotion.
"""
import argparse,hashlib,hmac,json,os,re
from datetime import date,datetime,time,timedelta
from pathlib import Path
import numpy as np
from krx_publication import KST,local
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_atr_forward_contract import verify_panel
from nova_atr_reversal_research import segments
from nova_sre_morning import calendar
import nova_rre_future_window as window
import nova_regime_reversal_v6 as v6
from nova_regime_gap_recovery_audit import run as source_run
from nova_evolution_forward_contract import digest
from nova_paper_cloud_ledger import require

POLICY=dict(version="RRE_PREOPEN_COMMITMENT_V1",window_policy_sha256=digest(window.POLICY),
    parent_policy_sha256=digest(v6.POLICY),start=window.START,signal_sessions=window.SIGNAL_SESSIONS,
    time_gate="08:00-08:55 KST AND >=2 MIN BEFORE ACTUAL OPEN",
    source="VERIFIED_CONTIGUOUS_ARCHIVE_THROUGH_DECISION_DAY",
    cooldown="PARENT_PER_CODE_RULE_FIVE_SESSIONS_FROM_HISTORY_START",
    commitment="HMAC_SHA256_DEDICATED_32_BYTE_KEY",raw_codes_exported=False,
    external_artifact_timestamp_verified=False,independent_holdout=False,
    signal_authorized=False,ranking_authorized=False,orders_enabled=False)

def scope(now,*,sessions=None,opening=None):
    now=local(now);start=date.fromisoformat(window.START)
    if now.date()<=start:return None
    ds=list(sessions if sessions is not None else reviewed_sessions(start,now.date()))
    require(ds==sorted(set(ds)) and all(start<=d<=now.date() for d in ds),"CALENDAR")
    if now.date() not in ds or len(ds)<2:return None
    if opening is None:opening=calendar(now.date())
    if opening is None:return None
    opening=local(opening)
    if opening.date()!=now.date() or not time(8)<=now.time()<time(8,55) or opening-now<timedelta(minutes=2):return None
    decision=ds[-2]
    if ds.index(decision)>=window.SIGNAL_SESSIONS:return None
    return (decision.strftime("%Y%m%d"),now.strftime("%Y%m%d"),opening.isoformat())

def key_bytes(value):
    require(isinstance(value,str) and re.fullmatch(r"[0-9a-fA-F]{64}",value) is not None,"COMMITMENT_KEY_REQUIRED")
    return bytes.fromhex(value)

def entries(frames,idx,days,chosen,decision):
    require(days==sorted(set(days)) and days[-1]==decision and 66<=len(days)<=900,"ASOF")
    require(set(frames)==set(idx)==set(chosen)==set(v6.v2.v1.MARKETS),"MARKETS")
    out=[];last={}
    for m in v6.v2.v1.MARKETS:
        verify_panel(m,chosen[m])
        require(frames[m].code.isin(chosen[m]).all() and set(idx[m])==set(days),"PANEL")
        require(all(np.isfinite(x) and x>0 for x in idx[m].values()),"INDEX")
        for g in segments(frames[m],days):
            if len(g)<66:continue
            masks,state,safe=v6.masks(g,idx[m]);code=str(g.code.iloc[0])
            for rule in v6.RULES:
                hits=masks[rule]&safe&state.eq(v6.TARGETS[rule])
                for i in np.flatnonzero(hits.to_numpy()):
                    s=int(g.seq.iloc[i]);k=(m,code,rule)
                    if s<=last.get(k,-1):continue
                    last[k]=s+5
                    if str(g.day.iloc[i])==decision:out.append((m,code,rule))
    require(len(out)==len(set(out)) and len(out)<=4800,"COMMITMENT_SIZE")
    return sorted(out)

def make_commitment(rows,source_hash,day,entry,opening,run_id,key):
    require(isinstance(source_hash,str) and re.fullmatch("[0-9a-f]{64}",source_hash) is not None,"SOURCE_HASH")
    require(isinstance(run_id,str) and re.fullmatch("[0-9]+",run_id) is not None,"RUN_ID")
    require(day<entry and day>=window.START and len(rows)==len(set(rows)),"SCOPE")
    require(all(m in v6.v2.v1.MARKETS and r in v6.RULES and re.fullmatch("[0-9A-Z]{6}",c) for m,c,r in rows),"ENTRY")
    meta=dict(policy_sha256=digest(POLICY),source_archive_sha256=source_hash,decision_day=day,
              entry_day=entry,opening_kst=opening,run_id=run_id)
    body=json.dumps(dict(meta,entries=sorted(rows)),sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    tag=hmac.new(key,body,hashlib.sha256).hexdigest()
    return dict(meta,state="PREOPEN_COMMITMENT_DRAFT",commitment_hmac_sha256=tag,
        external_artifact_timestamp_verified=False,raw_codes_exported=False,independent_holdout=False,
        orders_enabled=False,signal_authorized=False,ranking_authorized=False,db_write=False,provider_calls=0)

def verify_commitment(receipt,rows,key,artifact_created_at,*,expected_run_id,expected_scope,expected_source_hash):
    # Caller must independently retrieve authentic GitHub run/artifact metadata.
    # A supplied timestamp alone is never proof of that provenance.
    day,entry,opening=expected_scope
    created=local(artifact_created_at);op=local(datetime.fromisoformat(opening))
    require(created.strftime("%Y%m%d")==entry and time(8)<=created.time()<time(8,55) and created<op,"ARTIFACT_TIME")
    expected=make_commitment(rows,expected_source_hash,day,entry,opening,expected_run_id,key)
    require(receipt==expected,"RECEIPT_MISMATCH")
    return dict(state="COMMITMENT_CONTENT_AND_TIME_CHECKED",independent_metadata_provenance_verified=False,
        signal_authorized=False,orders_enabled=False)

def preflight(dsn):
    def inspect(frames,idx,days,*,chosen):
        for m in chosen:verify_panel(m,chosen[m])
        return dict(last_contiguous_day=days[-1],sessions=len(days))
    p=source_run(dsn,extra_evaluator=inspect)
    return dict(state="SOURCE_PREFLIGHT_ONLY",**p["reversal_v2"],published_through=p["published_through"],
        missing_or_after_gap=p["missing_or_after_gap"],commitment_key_configured=bool(os.getenv("NOVA_RRE_COMMITMENT_KEY")),
        external_artifact_timestamp_verified=False,db_write=False,provider_calls=0,signal_authorized=False,orders_enabled=False)

def capture(dsn,key,run_id,*,clock=None,read=source_run,scope_for=scope):
    clock=clock or (lambda:datetime.now(KST))
    first=scope_for(clock())
    if first is None:return dict(state="OUTSIDE_CAPTURE_WINDOW",signal_authorized=False,orders_enabled=False)
    day,entry,opening=first
    def collect(frames,idx,days,*,chosen):
        if days[-1]!=day:return None
        return entries(frames,idx,days,chosen,day)
    p=read(dsn,extra_evaluator=collect)
    if p["missing_or_after_gap"] or p["last_day"]!=day or p["reversal_v2"] is None:
        return dict(state="SOURCE_NOT_READY",signal_authorized=False,orders_enabled=False)
    if scope_for(clock())!=first:return dict(state="CAPTURE_DEADLINE_PASSED",signal_authorized=False,orders_enabled=False)
    return make_commitment(p["reversal_v2"],p["archive_sha256"],day,entry,opening,run_id,key)

def main():
    a=argparse.ArgumentParser();a.add_argument("mode",choices=("preflight","capture"));a.add_argument("--output",default="rre-preopen-commitment.json");args=a.parse_args()
    try:
        require(os.getenv("GITHUB_REPOSITORY")=="malmalll40-collab/nova-ai-trading-v3" and os.getenv("GITHUB_REF")=="refs/heads/main" and os.getenv("GITHUB_RUN_ATTEMPT")=="1","TRUSTED_MAIN")
        require(os.getenv("GITHUB_EVENT_NAME") in (("push","workflow_dispatch") if args.mode=="preflight" else ("workflow_dispatch",)),"EVENT")
        dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN","");require(bool(dsn),"SOURCE_CONFIGURATION")
        q=preflight(dsn) if args.mode=="preflight" else capture(dsn,key_bytes(os.getenv("NOVA_RRE_COMMITMENT_KEY")),os.getenv("GITHUB_RUN_ID",""))
        Path(args.output).write_text(json.dumps(q,sort_keys=True,separators=(",",":"),allow_nan=False),encoding="utf-8")
        print("RRE_PREOPEN_STATUS",json.dumps({k:v for k,v in q.items() if k!="commitment_hmac_sha256"},allow_nan=False),flush=True)
    except Exception as exc:
        print("RRE_PREOPEN_BLOCKED",json.dumps(dict(error_type=type(exc).__name__,signal_authorized=False,orders_enabled=False)),flush=True)
        raise SystemExit(1) from None
if __name__=="__main__":main()
