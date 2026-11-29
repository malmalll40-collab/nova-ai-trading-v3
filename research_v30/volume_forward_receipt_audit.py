"""Offline receipt integrity audit, never authenticates external evidence or activates collection.

Canonical payload JSON (UTF-8, sorted keys, no whitespace or NaN). Hash binds
protocol, seq, signal_day, previous and payload. External timestamp/anchor and
official calendar must be independently authenticated outside this module.
"""
import hashlib
import json
import re
from datetime import datetime, date
from research_v30.volume_persistence_forward_selector import select

PROTOCOL="NOVA-VOLUME-PERSISTENCE-FORWARD-20261129-01"
HEX=re.compile(r"[0-9a-f]{64}")

def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)

def digest(seq,day,previous,payload):
    return hashlib.sha256(canonical(dict(protocol=PROTOCOL,seq=seq,signal_day=day,
        previous=previous,payload=payload)).encode("utf-8")).hexdigest()

def stamp(value):
    t=datetime.fromisoformat(value)
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError("timezone required")
    return t

def is_hash(x):
    return isinstance(x,str) and HEX.fullmatch(x) is not None

def audit(schedule, rows, anchors, expected_protocol_hash, expected_code_hashes):
    """Check a prefix against separately supplied calendar and anchor digests.

    schedule: 250 ordered entries {day,open,close,next_open}, ISO times.
    rows: DB-exported objects with ISO strings and canonical payload string.
    anchors: mapping of receipt hash to externally supplied timestamp string.
    expected hashes: trusted values selected outside the receipt itself.
    No outputs include security codes or credentials.
    """
    if len(schedule)!=250 or not is_hash(expected_protocol_hash):
        raise ValueError("invalid calendar or protocol hash")
    if not isinstance(expected_code_hashes,dict) or not expected_code_hashes or not all(is_hash(x) for x in expected_code_hashes.values()):
        raise ValueError("invalid expected code hashes")
    days=[s["day"] for s in schedule]
    if days!=sorted(set(days)) or any(date.fromisoformat(d).isoformat()!=d for d in days):
        raise ValueError("invalid session order")
    for i,s in enumerate(schedule):
        opening,closing,next_open=map(stamp,(s["open"],s["close"],s["next_open"]))
        if not opening<closing<next_open:
            raise ValueError("invalid session window")
        if i<249 and next_open!=stamp(schedule[i+1]["open"]):
            raise ValueError("disconnected schedule")
    if not rows:
        return {"status":"NOT_ACTIVATED","signal_sessions":0,"activation_authorized":False,"orders_enabled":False}
    if len(rows)>251:
        raise ValueError("too many receipts")
    previous=None
    last_received=None
    for i,row in enumerate(rows):
        seq=i-1
        day=None if seq==-1 else days[seq]
        if row["protocol"]!=PROTOCOL or type(row["seq"]) is not int or row["seq"]!=seq or row["signal_day"]!=day or row["previous"]!=previous:
            raise ValueError("sequence or day mismatch")
        payload=json.loads(row["payload"])
        if canonical(payload)!=row["payload"]:
            raise ValueError("noncanonical payload")
        h=digest(seq,day,previous,payload)
        if row["receipt"]!=h or h not in anchors:
            raise ValueError("hash or anchor missing")
        received,anchored=stamp(row["received_at"]),stamp(anchors[h])
        if anchored<received or (last_received is not None and received<last_received):
            raise ValueError("invalid timestamp ordering")
        if seq==-1:
            if payload!={"kind":"activation","protocol_hash":expected_protocol_hash,"code_hashes":expected_code_hashes}:
                raise ValueError("activation hashes mismatch")
            if anchored>=stamp(schedule[0]["open"]):
                raise ValueError("late activation")
        else:
            s=schedule[seq]
            if not stamp(s["close"])<=received<=anchored<stamp(s["next_open"]):
                raise ValueError("late or premature signal")
            if set(payload)!={"kind","source_hash","feature_rows","baseline","challenger"} or payload["kind"]!="signal" or not is_hash(payload["source_hash"]):
                raise ValueError("invalid signal payload")
            out=select(day,payload["feature_rows"])
            if payload["baseline"]!=out["baseline"] or payload["challenger"]!=out["challenger"]:
                raise ValueError("selection mismatch")
        previous=h;last_received=received
    return {"status":"LOCAL_CONSISTENCY_ONLY_EXTERNAL_AUTH_REQUIRED",
        "signal_sessions":len(rows)-1,"remaining_sessions":251-len(rows),
        "full_window":len(rows)==251,"activation_authorized":False,
        "receipt_verified":False,"orders_enabled":False}

def self_test():
    from datetime import timedelta,timezone
    start=datetime(2026,12,1,0,tzinfo=timezone.utc)
    schedule=[]
    for i in range(250):
        t=start+timedelta(days=i)
        schedule.append(dict(day=t.date().isoformat(),open=t.isoformat(),
            close=(t+timedelta(hours=6)).isoformat(),next_open=(t+timedelta(days=1)).isoformat()))
    ph="a"*64; ch={"selector":"b"*64}
    activation=dict(kind="activation",protocol_hash=ph,code_hashes=ch)
    def row(seq,day,prev,p,t):
        h=digest(seq,day,prev,p)
        return dict(protocol=PROTOCOL,seq=seq,signal_day=day,previous=prev,receipt=h,payload=canonical(p),received_at=t)
    r0=row(-1,None,None,activation,(start-timedelta(hours=2)).isoformat())
    p=dict(kind="signal",source_hash="c"*64,feature_rows=[],baseline=[],challenger=[])
    r1=row(0,schedule[0]["day"],r0["receipt"],p,schedule[0]["close"])
    a={r0["receipt"]:r0["received_at"],r1["receipt"]:r1["received_at"]}
    assert audit(schedule,[],{},ph,ch)["status"]=="NOT_ACTIVATED"
    result=audit(schedule,[r0,r1],a,ph,ch)
    assert result["signal_sessions"]==1 and not result["receipt_verified"] and not result["activation_authorized"]
    def rejects(rows,anchors):
        try:
            audit(schedule,rows,anchors,ph,ch)
        except ValueError:
            return
        raise AssertionError("unexpected acceptance")
    rejects([r0,dict(r1,payload=canonical(dict(p,baseline=["000001"])))],a)
    rejects([r0,dict(r1,seq=1)],a)
    rejects([r0,r1],{r0["receipt"]:r0["received_at"]})
    rejects([r0,r1],dict(a,**{r1["receipt"]:schedule[0]["next_open"]}))
    bad=row(0,schedule[0]["day"],r0["receipt"],dict(p,baseline=["000001"]),r1["received_at"])
    rejects([r0,bad],dict(a,**{bad["receipt"]:bad["received_at"]}))
    print("Receipt integrity checks passed (synthetic only).")

if __name__=="__main__":
    self_test()
