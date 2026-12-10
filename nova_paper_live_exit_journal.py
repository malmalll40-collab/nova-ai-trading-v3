"""Canonical live-exit journal bound to a verified stored entry.

Separate from daily-bar outcome research. Only state-changing virtual exits
are journaled; absence of a record is NOT evidence of continuous observation.
The caller must independently verify live source, clock and entry persistence.
No provider connection, scheduler, actual order or production mutation.
"""
from datetime import datetime
from krx_publication import local
from krx_calendar_verified import get_krx_calendar
from nova_paper_cloud_ledger import require,stamp,integer
import nova_evolution_forward_contract as f
import nova_paper_depth_store as entry
import nova_paper_evolution_bridge as bridge
import nova_paper_live_exit_state as live

POLICY=dict(version="PAPER_LIVE_EXIT_JOURNAL_V1",parent_sha=live.POLICY_SHA,
    horizon_sessions=f.H,record="INTENT_CHANGE_OR_NONZERO_FILL_ONLY",
    cap_per_position=1000,virtual_only=True,orders_enabled=False)
POLICY_SHA=f.digest(POLICY)
MAX_BYTES=16384

def result(state,**extra):
    return dict(state=state,policy_sha256=POLICY_SHA,virtual_only=True,
        orders_enabled=False,actual_fill_verified=False,signal_authorized=False,
        provider_calls=0,db_write=False,production_mutation=False,
        independent_performance_verified=False,continuous_monitoring_verified=False,**extra)

def seed(entry_row,parents,sessions,source_days,source_times):
    # Caller must fetch immutable rows from the restricted research DB.
    q=entry.read_batch(entry_row,parents,sessions,source_days,source_times)
    receipt=q["receipt"]
    observed=stamp(receipt["observed_at"])
    rd=bridge.build(parents,sessions,observed,source_days,source_times)["rounds"][-1]
    require(rd["entry_day"]==receipt["entry_day"],"ENTRY_DAY")
    out={}
    for arm in f.POLICY["arms"]:
        items=receipt["preview"]["arms"][arm]["candidates"]
        candidates=rd["arms"][arm]["candidates"]
        require(len(items)==len(candidates),"COUNT")
        for item,c in zip(items,candidates):
            require(item["receipt_sha256"]==c["receipt_sha256"],"RECEIPT")
            if not item["filled"]:continue
            p=live.initial(item["symbol"],item["receipt_sha256"],observed.isoformat(),
                item["filled"],item["notional"],c["atr"])
            require(p["entry_fee"]==item["fee"],"ENTRY_FEE")
            key=(arm,item["symbol"]);require(key not in out,"DUPLICATE")
            out[key]=dict(entry_day=receipt["entry_day"],entry_digest=entry_row[4],
                arm=arm,symbol=item["symbol"],position=p)
    return out

def scope(seed_,sessions,now):
    now=local(now);ds=f.days_checked(sessions)
    day=stamp(seed_["position"]["entry_at"]).date()
    require(day in ds and now.date() in ds and ds[-1]<=now.date(),"CALENDAR")
    offset=ds.index(now.date())-ds.index(day)
    require(0<=offset<POLICY["horizon_sessions"],"HORIZON")
    cal=get_krx_calendar(now.date());d=now.date().isoformat()
    require(cal.is_session(d),"SESSION")
    op=local(cal.session_open(d).to_pydatetime())
    close=local(cal.session_close(d).to_pydatetime())
    require(op<=now<close,"SESSION")
    return op,close,offset==POLICY["horizon_sessions"]-1 and (close-now).total_seconds()<=60

def canonical(obj):
    import json,hashlib
    raw=json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    require(0<len(raw)<=MAX_BYTES,"PACK_SIZE")
    return raw,hashlib.sha256(raw).hexdigest()

def next_record(seed_,position,book,now,sessions):
    require(isinstance(now,datetime) and now.utcoffset() is not None,"CLOCK")
    op,close,horizon=scope(seed_,sessions,now)
    q=live.step(position,book,now,op,close,horizon_exit=horizon)
    if "event" not in q:return result(q["state"])
    event=q["event"]
    if not event["filled"] and event["intent"]==position["intent"]:
        return result("NO_STATE_CHANGING_EXIT")
    payload=dict(policy_sha256=POLICY_SHA,entry_day=seed_["entry_day"],
        entry_digest=seed_["entry_digest"],arm=seed_["arm"],symbol=seed_["symbol"],
        evaluated_at=local(now).isoformat(),book=book,event=event,position=q["position"])
    raw,h=canonical(payload)
    return result("EXIT_RECORD_READY",payload=payload,digest=h,packed=raw,
        closed_pnl_krw=q["closed_pnl_krw"])

def replay(seed_,records,sessions,now):
    """Recompute from the verified original position, not an uploaded state."""
    import json
    require(isinstance(records,list) and len(records)<=POLICY["cap_per_position"],"CAP")
    pos=seed_["position"];pnl=None
    for i,row in enumerate(records,1):
        seq,h,packed,stored=row;raw=bytes(packed)
        require(seq==i,"SEQUENCE")
        q=json.loads(raw);require(canonical(q)==(raw,h),"DIGEST")
        when=stamp(q["evaluated_at"]);stored=local(stored)
        require(when<=stored<=local(now) and (stored-when).total_seconds()<=10,"CLOCK")
        ds=[d for d in sessions if d<=when.date()]
        fresh=next_record(seed_,pos,q["book"],when,ds)
        require(fresh["state"]=="EXIT_RECORD_READY" and fresh["payload"]==q
                and fresh["digest"]==h,"REPLAY")
        pos=q["position"];pnl=fresh["closed_pnl_krw"]
    return result("EXIT_JOURNAL_REPLAY_OK",position=pos,record_count=len(records),
        closed_pnl_krw=pnl,position_closed=pos["remaining"]==0)
