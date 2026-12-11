"""Append-only RRE commitment ledger, inactive until separate reviewed activation.

Accept metadata only from an authenticated caller. Storing an envelope does
not authenticate GitHub provenance, prove HMAC content or verify a holdout.
No raw candidate identifiers or secrets in the database.
"""
import hashlib,json,re
from datetime import datetime,date,time
from krx_publication import local,KST
from nova_rre_preopen_commitment import POLICY,scope
from nova_evolution_forward_contract import digest as policy_digest
from nova_paper_cloud_ledger import require
TABLE="nova_rre_commitment_v1.receipt"
ROLE="nova_rre_commitment_writer"
MAX_ROWS=60
LOCK=601576476
SAFETY=dict(signal_authorized=False,ranking_authorized=False,orders_enabled=False,
    independent_holdout=False,independent_metadata_provenance_verified=False,hmac_content_verified=False)
RECEIPT_KEYS={"policy_sha256","source_archive_sha256","decision_day","entry_day","opening_kst","run_id",
 "state","commitment_hmac_sha256","external_artifact_timestamp_verified","raw_codes_exported",
 "independent_holdout","orders_enabled","signal_authorized","ranking_authorized","db_write","provider_calls"}
META_KEYS={"repository","workflow_path","event","branch","run_id","run_attempt","run_status","run_conclusion",
 "head_sha","artifact_id","artifact_name","artifact_created_at","artifact_sha256"}
def hex64(x):return isinstance(x,str) and re.fullmatch("[0-9a-f]{64}",x) is not None
def posint(x):return type(x) is int and 0<x<2**63
def canonical(q):return json.dumps(q,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def validate(receipt,meta,*,scope_for=scope):
    require(isinstance(receipt,dict) and set(receipt)==RECEIPT_KEYS,"RECEIPT_SCHEMA")
    require(receipt["state"]=="PREOPEN_COMMITMENT_DRAFT" and receipt["policy_sha256"]==policy_digest(POLICY),"POLICY")
    require(hex64(receipt["source_archive_sha256"]) and hex64(receipt["commitment_hmac_sha256"]),"DIGEST")
    require(all(receipt[k] is False for k in ("external_artifact_timestamp_verified","raw_codes_exported","independent_holdout","orders_enabled","signal_authorized","ranking_authorized","db_write")) and type(receipt["provider_calls"]) is int and receipt["provider_calls"]==0,"SAFETY")
    require(isinstance(meta,dict) and set(meta)==META_KEYS,"METADATA_SCHEMA")
    require(meta["repository"]=="malmalll40-collab/nova-ai-trading-v3" and (meta["workflow_path"],meta["event"]) in ((".github/workflows/nova-rre-preopen-commitment.yml","workflow_dispatch"),(".github/workflows/nova-rre-scheduled-capture.yml","schedule")) and meta["branch"]=="main","METADATA_ORIGIN")
    require(posint(meta["run_id"]) and posint(meta["artifact_id"]) and type(meta["run_attempt"]) is int and meta["run_attempt"]==1 and meta["run_status"]=="completed" and meta["run_conclusion"]=="success","RUN")
    require(isinstance(meta["head_sha"],str) and re.fullmatch("[0-9a-f]{40}",meta["head_sha"]) is not None and hex64(meta["artifact_sha256"]),"ARTIFACT_DIGEST")
    require(receipt["run_id"]==str(meta["run_id"]) and meta["artifact_name"]=="rre-preopen-commitment-"+receipt["run_id"],"ARTIFACT_IDENTITY")
    created=local(datetime.fromisoformat(meta["artifact_created_at"]))
    expected=scope_for(created)
    require(expected is not None and expected==(receipt["decision_day"],receipt["entry_day"],receipt["opening_kst"]),"ARTIFACT_TIME_SCOPE")
    require(date.fromisoformat(receipt["decision_day"]).strftime("%Y%m%d")==receipt["decision_day"] and date.fromisoformat(receipt["entry_day"]).strftime("%Y%m%d")==receipt["entry_day"],"DATE")
    q=dict(version=1,kind="METADATA_ENVELOPE_ONLY",receipt=receipt,metadata=meta,**SAFETY)
    body=canonical(q);require(len(body)<=8192,"BODY_CAP")
    return body,hashlib.sha256(body).hexdigest()
def decode(row,*,scope_for=scope):
    day,entry,run_id,artifact_id,created,dg,body,stored=row
    body=bytes(body);q=json.loads(body)
    expected,want=validate(q["receipt"],q["metadata"],scope_for=scope_for)
    r=q["receipt"];m=q["metadata"]
    require(body==expected and dg==want and day==date.fromisoformat(r["decision_day"]) and entry==date.fromisoformat(r["entry_day"]) and run_id==m["run_id"] and artifact_id==m["artifact_id"] and created==datetime.fromisoformat(m["artifact_created_at"]) and stored>=created,"READBACK")
    return q
def identity(c):
    require(c.execute("SELECT current_database(),current_user").fetchone()==("nova_research",ROLE),"WRITER_IDENTITY")
    c.execute("SET LOCAL statement_timeout='5s'")
    c.execute("SET LOCAL lock_timeout='2s'")
    require(c.execute("SELECT has_table_privilege(current_user,%s,'UPDATE,DELETE,TRUNCATE,TRIGGER')",(TABLE,)).fetchone()==(False,),"WRITER_MUTATION_PRIVILEGE")
COLS="decision_day,entry_day,run_id,artifact_id,artifact_created_at,digest,body,stored_at"
def store(db,receipt,meta):
    # Separate reviewed caller must authenticate actual GitHub metadata before
    # invocation. This helper is deliberately not a CLI or automatic writer.
    body,dg=validate(receipt,meta)
    d=date.fromisoformat(receipt["decision_day"]);e=date.fromisoformat(receipt["entry_day"])
    created=datetime.fromisoformat(meta["artifact_created_at"])
    with db() as c:
        identity(c);c.execute("SELECT pg_advisory_xact_lock(%s)",(LOCK,))
        old=c.execute(f"SELECT {COLS} FROM {TABLE} WHERE decision_day=%s",(d,)).fetchone()
        if old:
            decode(old);require(old[5]==dg and bytes(old[6])==body,"EXISTING_RECEIPT_CONFLICT")
        else:
            require(c.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]<MAX_ROWS,"ROW_CAP")
            c.execute(f"INSERT INTO {TABLE}(decision_day,entry_day,run_id,artifact_id,artifact_created_at,digest,body) VALUES(%s,%s,%s,%s,%s,%s,%s)",(d,e,meta["run_id"],meta["artifact_id"],created,dg,body))
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY");identity(c)
        row=c.execute(f"SELECT {COLS} FROM {TABLE} WHERE decision_day=%s",(d,)).fetchone()
        require(row is not None,"READBACK_MISSING");decode(row)
        require(row[5]==dg and bytes(row[6])==body,"READBACK_CONFLICT")
    return dict(state="EXISTING_ENVELOPE_READBACK" if old else "ENVELOPE_INSERT_READBACK",decision_day=receipt["decision_day"],digest=dg,**SAFETY)
def read(db):
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY");identity(c)
        rows=c.execute(f"SELECT {COLS} FROM {TABLE} ORDER BY decision_day LIMIT 61").fetchall()
        require(len(rows)<=MAX_ROWS,"ROW_CAP")
        return [decode(r) for r in rows]
