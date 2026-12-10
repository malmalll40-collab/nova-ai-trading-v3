"""Pure virtual intraday exit state machine for independently verified KRX books.

Not a broker, persistence layer, source verifier, live scheduler or production
signal. Trusted caller must supply the reviewed session clock and an immutable
entry receipt. Never replay a quote, assume a fill at a stop, or sell twice.
"""
from datetime import datetime
from math import isfinite
from nova_paper_cloud_ledger import require,integer,stamp,fee,SYMBOL
from nova_paper_depth_exit_replay import levels
from nova_paper_depth_model import simulate
from nova_paper_depth_receipt import BOOK_KEYS
from krx_publication import local
from nova_evolution_forward_contract import digest,valid_hash

POLICY=dict(version="PAPER_LIVE_EXIT_STATE_V1",cost_bps=30,stop_atr=2,target_atr=3,
    trigger="BEST_EXECUTABLE_BID",stop_fill="VISIBLE_BIDS_ONLY",
    target_fill="LIMIT_AT_TARGET_OR_BETTER",partial="STICKY_EXIT_INTENT_NEW_QUOTE_ONLY",
    max_updates=1000,virtual_only=True,orders_enabled=False)
POLICY_SHA=digest(POLICY)
VERIFIED=("symbol_verified","exchange_verified","session_verified",
    "quantity_shares_verified","price_krw_verified","source_verified")

def result(state,**extra):
    return dict(state=state,virtual_only=True,orders_enabled=False,provider_calls=0,
        db_write=False,signal_authorized=False,actual_fill_verified=False,
        execution_authorized=False,production_mutation=False,**extra)

def sealed(p):
    return dict(p,state_sha256=digest(p))

def initial(symbol,receipt_sha256,entry_at,quantity,notional,atr):
    require(isinstance(symbol,str) and SYMBOL.fullmatch(symbol) is not None and valid_hash(receipt_sha256),"IDENTITY")
    require(integer(quantity,1,1000000) and integer(notional,1,10**12),"ENTRY")
    require(type(atr) in (int,float) and isfinite(atr) and atr>0,"ATR")
    stop,target=levels(notional,quantity,atr)
    return sealed(dict(policy_sha256=POLICY_SHA,symbol=symbol,receipt_sha256=receipt_sha256,
        entry_at=stamp(entry_at).isoformat(),quantity=quantity,entry_notional=notional,
        entry_fee=fee(notional,30),stop=stop,target=target,remaining=quantity,
        sold_notional=0,sold_fees=0,updates=0,last_reference=None,intent=None,
        last_event_sha256=None))

def check(p):
    require(isinstance(p,dict),"STATE")
    q={k:v for k,v in p.items() if k!="state_sha256"}
    require(set(q)=={"policy_sha256","symbol","receipt_sha256","entry_at","quantity","entry_notional",
        "entry_fee","stop","target","remaining","sold_notional","sold_fees","updates",
        "last_reference","intent","last_event_sha256"} and p.get("state_sha256")==digest(q),"STATE_HASH")
    require(q["policy_sha256"]==POLICY_SHA and valid_hash(q["receipt_sha256"]) and SYMBOL.fullmatch(q["symbol"]) is not None,"STATE_SCOPE")
    require(integer(q["quantity"],1,1000000) and integer(q["remaining"],0,q["quantity"]) and
        integer(q["entry_notional"],1,10**12) and q["entry_fee"]==fee(q["entry_notional"],30)
        and integer(q["sold_notional"],0,10**12) and integer(q["sold_fees"],0,10**12)
        and integer(q["updates"],0,POLICY["max_updates"])
        and integer(q["stop"],1,100000000) and integer(q["target"],1,100000000)
        and q["stop"]*q["quantity"]<q["entry_notional"]<q["target"]*q["quantity"]
        and q["intent"] in (None,"STOP","TARGET","HORIZON"),"STATE_ACCOUNTING")
    require((q["last_reference"] is None)==(q["updates"]==0) and
        (q["last_event_sha256"] is None)==(q["updates"]==0),"STATE_SEQUENCE")
    if q["updates"]:
        require(valid_hash(q["last_event_sha256"]) and stamp(q["last_reference"])>=stamp(q["entry_at"]),"STATE_SEQUENCE")
    if q["remaining"]==q["quantity"]:
        require(q["sold_notional"]==q["sold_fees"]==0,"STATE_SALES")
    else:require(q["intent"] is not None and q["sold_notional"]>0,"STATE_SALES")
    return q

def step(position,book,now,opening,closing,*,horizon_exit=False):
    """Return next hypothetical state and immutable event; no external mutation.

    A trusted caller must supply actual KRX open/close and decide horizon based
    on the original fixed session policy. Horizon is allowed only in last 60s.
    """
    try:
        p=check(position)
        if not p["remaining"]:return result("POSITION_CLOSED",position=position)
        if p["updates"]>=POLICY["max_updates"]:return result("UPDATE_CAP",position=position)
        require(type(horizon_exit) is bool,"HORIZON")
        require(all(isinstance(t,datetime) and t.utcoffset() is not None for t in (now,opening,closing)),"CLOCK")
        now,opening,closing=map(local,(now,opening,closing))
        if not opening<=now<closing or opening.date()!=closing.date() or now.date()!=opening.date():
            return result("OUTSIDE_SESSION",position=position)
        if horizon_exit and (closing-now).total_seconds()>60:
            return result("HORIZON_WINDOW_BLOCKED",position=position)
        if not isinstance(book,dict) or set(book)!=BOOK_KEYS or any(book[k] is not True for k in VERIFIED):
            return result("UNVERIFIED_BOOK",position=position)
        if book["symbol"]!=p["symbol"] or book["exchange"]!="KRX":
            return result("BOOK_SCOPE_BLOCKED",position=position)
        ref=stamp(book["reference_time"]);observed=stamp(book["observed_at"])
        if not max(opening,stamp(p["entry_at"]))<=ref<=observed<=now or (now-ref).total_seconds()>2:
            return result("STALE_OR_PREENTRY",position=position)
        if p["last_reference"] is not None and ref<=stamp(p["last_reference"]):
            return result("DUPLICATE_OR_OLDER_QUOTE",position=position)
        # Validate all levels before looking at the executable bid.
        probe=simulate(symbol=p["symbol"],side="sell",quantity=1,limit=None,
            created_at=max(opening,stamp(p["entry_at"])).isoformat(),now=now.isoformat(),book=book,bps=30)
        if probe["state"] not in ("SNAPSHOT_FULL","SNAPSHOT_NO_FILL"):
            return result("BOOK_VALIDATION_BLOCKED",position=position)
        bid=next((x["price"] for x in book["bids"] if x["shares"]>0),None)
        intent=p["intent"]
        # A protective stop or horizon can override a partially filled target.
        if bid is not None and bid<=p["stop"]:intent="STOP"
        elif horizon_exit and intent!="STOP":intent="HORIZON"
        elif intent is None and bid is not None and bid>=p["target"]:intent="TARGET"
        sim=None
        if intent is not None:
            sim=simulate(symbol=p["symbol"],side="sell",quantity=p["remaining"],
                limit=p["target"] if intent=="TARGET" else None,
                created_at=max(opening,stamp(p["entry_at"])).isoformat(),now=now.isoformat(),book=book,bps=30)
            require(sim["state"] in ("SNAPSHOT_FULL","SNAPSHOT_PARTIAL","SNAPSHOT_NO_FILL"),"SIMULATION")
        sold=sim["filled"] if sim else 0;gross=sim["notional"] if sim else 0;cost=sim["fee"] if sim else 0
        event=dict(previous_state_sha256=position["state_sha256"],previous_event_sha256=p["last_event_sha256"],
            reference_time=ref.isoformat(),observed_at=observed.isoformat(),book_sha256=digest(book),
            intent=intent,filled=sold,notional=gross,fee=cost,levels=sim["levels"] if sim else [],
            virtual_only=True,orders_enabled=False)
        event=dict(event,event_sha256=digest(event))
        p.update(remaining=p["remaining"]-sold,sold_notional=p["sold_notional"]+gross,
            sold_fees=p["sold_fees"]+cost,updates=p["updates"]+1,last_reference=ref.isoformat(),
            intent=intent,last_event_sha256=event["event_sha256"])
        nxt=sealed(p);check(nxt)
        status="VIRTUAL_EXIT_COMPLETE" if not p["remaining"] else "VIRTUAL_EXIT_PARTIAL" if sold else "VIRTUAL_EXIT_WAIT" if intent else "MONITORING"
        pnl=p["sold_notional"]-p["sold_fees"]-p["entry_notional"]-p["entry_fee"] if not p["remaining"] else None
        return result(status,position=nxt,event=event,closed_pnl_krw=pnl)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return result("EXIT_INPUT_BLOCKED",position=position)
