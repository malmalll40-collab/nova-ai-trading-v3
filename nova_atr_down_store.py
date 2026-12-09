"""Separate insert-only D1–D3 evidence store. No automatic DDL or activation."""
from datetime import date,datetime
import hashlib,json,math
from krx_publication import local
import nova_atr_forward_contract as b
import nova_atr_down_forward_contract as d
import nova_atr_down_index_source as ix
TABLE="nova_atr_down_v1.evidence"
LOCK=601576249

def validate(q):
    if q.get("state")!="DOWN_ATR_PREVIEW_ONLY" or q.get("policy_sha256")!=d.POLICY_SHA or any(q.get(k) is not False for k in ("signal_authorized","orders_enabled","independent_observation_verified","db_write")):
        raise ValueError("POLICY")
    now=local(datetime.fromisoformat(q["prepared_at"]));op=local(datetime.fromisoformat(q["entry_open"]))
    asof=date.fromisoformat(q["asof"])
    if now>=op or now.date()!=op.date() or not b.FIRST_ANCHOR<=asof<op.date():
        raise ValueError("DATE")
    source=q["source_days"]
    if not source or [x[0] for x in source]!=sorted(set(x[0] for x in source)) or source[-1][0]!=asof.strftime("%Y%m%d"):
        raise ValueError("SOURCE")
    if any(len(x)!=2 or len(x[1])!=64 or any(c not in "0123456789abcdef" for c in x[1]) for x in source):
        raise ValueError("SOURCE_DIGEST")
    h=b.digest(dict(history=b.STOCK_SHA,index_seed=ix.SEED_SHA,days=source))
    if set(q["reports"])!=set(ix.MARKETS):
        raise ValueError("MARKETS")
    seen=set()
    for m,r in q["reports"].items():
        n=r["eligible_history_count"]
        if type(n) is not int or not 0<=n<=400 or r["panel_count"]!=400 or r["unverified_or_insufficient_count"]!=400-n or r["complete_panel_review"]!=(n==400) or len(r["rows"])>3*n:
            raise ValueError("COVERAGE")
        if r["state"]!="DOWN_ATR_PREVIEW_ONLY" or r["market"]!=m or r["policy_sha256"]!=d.POLICY_SHA or r["source_sha256"]!=h or r["asof"]!=q["asof"] or r["expected_entry_day"]!=op.date().strftime("%Y%m%d") or any(r.get(k) is not False for k in ("signal_authorized","orders_enabled","independent_observation_verified")):
            raise ValueError("REPORT")
        for x in r["rows"]:
            ident=b.digest({k:x[k] for k in ("market","code","anchor","rule","policy_sha256")})
            if x["market"]!=m or x["rule"] not in d.RULES or x["policy_sha256"]!=d.POLICY_SHA or x["source_sha256"]!=h or x["id"]!=ident or ident in seen or x["receipt_sha256"]!=b.receipt_hash(x) or x["signal_day"]!=asof.strftime("%Y%m%d") or x["prepared_at"]!=q["prepared_at"] or x["expected_open_at"]!=q["entry_open"] or x["expected_entry_day"]!=r["expected_entry_day"] or x["anchor_down"] is not True or type(x["entry_prior_down"]) is not bool or (x["rule"]==d.RULES[2] and not x["entry_prior_down"]) or any(x.get(k) is not False for k in ("signal_authorized","orders_enabled","independent_observation_verified")):
                raise ValueError("CANDIDATE")
            if not b.FIRST_ANCHOR.strftime("%Y%m%d")<=x["anchor"]<=x["signal_day"]:
                raise ValueError("ANCHOR")
            S,A,T,stop=[x[k] for k in ("original_stop","atr","target","new_stop")]
            if not all(math.isfinite(v) and v>0 for v in (S,A,T,stop)) or not math.isclose(S-A,stop) or not math.isclose(S+5*A,T):
                raise ValueError("LEVELS")
            seen.add(ident)
    raw=json.dumps(q,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    if not 0<len(raw)<=2097152:
        raise ValueError("SIZE")
    return now,op,raw,hashlib.sha256(raw).hexdigest()

def persist(dsn,q):
    import psycopg
    now,op,raw,h=validate(q)
    with psycopg.connect(dsn,connect_timeout=5) as db:
        db.execute("SET LOCAL statement_timeout='10s'")
        db.execute("SET LOCAL lock_timeout='2s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_atr_writer"):
            raise ValueError("WRITER_IDENTITY")
        if db.execute("SELECT pg_try_advisory_xact_lock(%s)",(LOCK,)).fetchone()!=(True,):
            raise ValueError("STORE_BUSY")
        actual=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        if not 0<=(actual-now).total_seconds()<=120 or actual>=op:
            raise ValueError("CLOCK_OR_LATE")
        if db.execute(f"SELECT 1 FROM {TABLE} WHERE entry_day=%s",(op.date(),)).fetchone():
            raise ValueError("IMMUTABLE_DAY_EXISTS")
        db.execute(f"INSERT INTO {TABLE}(entry_day,prepared_at,entry_open,digest,packed) VALUES(%s,%s,%s,%s,%s)",(op.date(),now,op,h,raw))
    with psycopg.connect(dsn,connect_timeout=5) as db:
        row=db.execute(f"SELECT digest,packed,stored_at FROM {TABLE} WHERE entry_day=%s",(op.date(),)).fetchone()
        if row is None or row[0]!=h or bytes(row[1])!=raw or not now<=local(row[2])<op:
            raise ValueError("READBACK")
    return dict(state="DOWN_ATR_EVIDENCE_READBACK_OK",entry_day=op.date().isoformat(),digest=h,stored_at=row[2].isoformat(),signal_authorized=False,orders_enabled=False,independent_observation_verified=False)

def read_batch(row):
    day,prepared,opening,h,packed,stored=row
    raw=bytes(packed)
    if not 0<len(raw)<=2097152 or hashlib.sha256(raw).hexdigest()!=h:
        raise ValueError("BATCH_DIGEST")
    q=json.loads(raw)
    now,op,canonical,digest=validate(q)
    if canonical!=raw or digest!=h or now!=prepared or op!=opening or day!=op.date() or not now<=local(stored)<op or (stored-now).total_seconds()>120:
        raise ValueError("BATCH_RECEIPT")
    return q
