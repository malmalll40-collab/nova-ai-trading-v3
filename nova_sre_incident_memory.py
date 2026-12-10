"""Reviewed incident memory. Exact historical evidence, never an authorization engine."""
import hashlib,json
from datetime import date

TABLE="nova_sre_incident_v1.evidence"
MAX_CASES=500
# Fixed structured evidence reviewed from actual DB and run receipts.
# These are point-in-time records, not assertions about current health.
CASES={
 "KRX_STAGE_20261209":{
  "version":1,"case_id":"KRX_STAGE_20261209","checked_day":"2026-12-11",
  "component":"KRX_STAGE","symptom":"PREEXISTING_CLAIM",
  "status":"VERIFIED_HISTORICAL_REPAIR","cause_verified":False,
  "source_sha256":"51c0f268bc917fc80d543b2348a13dd170275c5ecee78c3b7b691b5ef2bebba4",
  "target_sha256":"d65172b1bec6f2454b10a8271bcede5e7db00f5b0a268f2eeb3cc1b7cfde2a11",
  "reviewed_run":48634291005,"stock_rows":2770,"index_rows":2,
  "prior_attempt_state":"UNCERTAIN","claim_preserved":True,
  "action":"REVIEW_VERIFIED_ARCHIVE_AND_TERMINAL_RECORD"},
 "KIS_LEGACY_20261211":{
  "version":1,"case_id":"KIS_LEGACY_20261211","checked_day":"2026-12-11",
  "component":"KIS_QUOTA","symptom":"LEGACY_UNFINISHED",
  "status":"UNRESOLVED","cause_verified":False,"foreground":2,"research":1,
  "internal_cap":3,"account_quota_verified":False,
  "action":"PRESERVE_CLAIMS_REQUIRE_BOUND_TERMINAL_EVIDENCE"}
}
SAFETY=dict(automatic_recovery=False,claim_release=False,provider_calls=0,orders_enabled=False,signal_authorized=False)
def encode(case_id):
    if case_id not in CASES:raise ValueError("UNKNOWN_CASE")
    record=dict(CASES[case_id],**SAFETY)
    body=json.dumps(record,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    return body,hashlib.sha256(body).hexdigest()
def decode(case_id,digest,body):
    expected,want=encode(case_id)
    if digest!=want or bytes(body)!=expected:raise ValueError("CASE_INTEGRITY")
    return json.loads(expected)
def suggest(component,symptom,records):
    matches=[]
    for record in records:
        # Never trust arbitrary stored text or promote an unresolved incident.
        if not isinstance(record,dict) or record.get("case_id") not in CASES:continue
        body,digest=encode(record["case_id"])
        if record!=decode(record["case_id"],digest,body):continue
        if record["component"]==component and record["symptom"]==symptom:
            matches.append(dict(case_id=record["case_id"],status=record["status"],action=record["action"],cause_verified=record["cause_verified"]))
    return dict(state="REVIEW_MATCHES" if matches else "NO_REVIEWED_MATCH",matches=matches,
                fresh_evidence_required=True,**SAFETY)
def identity(c):
    if c.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_sre_writer"):
        raise ValueError("WRITER_IDENTITY")
    c.execute("SET LOCAL statement_timeout='5s'")
    c.execute("SET LOCAL lock_timeout='2s'")
def store(db,case_id):
    body,digest=encode(case_id)
    with db() as c:
        identity(c)
        c.execute("SELECT pg_advisory_xact_lock(601576251)")
        old=c.execute(f"SELECT digest,body FROM {TABLE} WHERE case_id=%s",(case_id,)).fetchone()
        if old:decode(case_id,*old)
        else:
            if c.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]>=MAX_CASES:raise ValueError("CASE_CAP")
            c.execute(f"INSERT INTO {TABLE}(case_id,digest,body) VALUES(%s,%s,%s)",(case_id,digest,body))
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        identity(c)
        row=c.execute(f"SELECT digest,body FROM {TABLE} WHERE case_id=%s",(case_id,)).fetchone()
        if row is None:raise ValueError("READBACK")
        decode(case_id,*row)
    return dict(state="EXISTING_CASE_READBACK_OK" if old else "CASE_INSERT_READBACK_OK",case_id=case_id,digest=digest,**SAFETY)
def read(db):
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        identity(c)
        rows=c.execute(f"SELECT case_id,digest,body FROM {TABLE} ORDER BY case_id LIMIT 501").fetchall()
        if len(rows)>MAX_CASES:raise ValueError("CASE_CAP")
        return [decode(*r) for r in rows]
