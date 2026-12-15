"""Bounded allowlisted DSN audit. No credentials, provider calls or data writes.

A hostname class is configuration evidence; SELECT 1 is not writer readiness.
Do not probe unknown or ambiguous routing or change any DSN.
"""
import json
import os
import sys
import re
from research_db_endpoint import endpoint_kind, direct_candidate

GROUPS = {
  "render": [
    "DATABASE_URL",
    "NOVA_VOLUME_RESEARCH_DSN",
    "NOVA_PAPER_CLOUD_DSN"
  ],
  "research": [
    "NOVA_ATR_SOURCE_READ_DSN",
    "NOVA_ATR_WRITER_DSN",
    "NOVA_EVOLUTION_WRITER_DSN",
    "NOVA_PAPER_DEPTH_WRITER_DSN",
    "NOVA_PAPER_CHALLENGER_WRITER_DSN",
    "NOVA_PAPER_RISK_VARIANT_WRITER_DSN",
    "NOVA_PAPER_EXIT_WRITER_DSN",
    "NOVA_RRE_COMMITMENT_WRITER_DSN"
  ],
  "collection": [
    "NOVA_VOLUME_RESEARCH_DSN",
    "NOVA_BREADTH_WRITER_DSN",
    "NOVA_UNIFIED_ARCHIVE_WRITER_DSN",
    "NOVA_SRE_WRITER_DSN",
    "NOVA_SRE_BROKER_READ_DSN"
  ]
}
SAFE = dict(db_write=False, provider_calls=0, orders_enabled=False,
            execution_authorized=False)

def error_code(exc):
    q = getattr(exc, "sqlstate", None)
    return q if isinstance(q, str) and re.fullmatch("[0-9A-Z]{5}", q) else None

def read_check(dsn, *, connect=None):
    if connect is None:
        import psycopg
        connect = psycopg.connect
    try:
        with connect(dsn, connect_timeout=5, prepare_threshold=None) as conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute("SET LOCAL statement_timeout = '3s'")
                cur.execute("SELECT 1")
                if cur.fetchone() != (1,):
                    return dict(read_status="READ_UNVERIFIED", sqlstate=None)
        return dict(read_status="READ_OK", sqlstate=None)
    except Exception as exc:
        return dict(read_status="READ_OR_CONNECT_FAILED", sqlstate=error_code(exc))

def audit(group, *, env=None, check=read_check):
    if group not in GROUPS:
        raise ValueError("AUDIT_SCOPE")
    env = os.environ if env is None else env
    rows = []
    for name in GROUPS[group]:
        raw = env.get(name, "")
        dsn = raw.strip() if isinstance(raw, str) else ""
        row = dict(variable=name, configured=bool(dsn), endpoint_kind=endpoint_kind(dsn),
                   direct_variant_available=False, read_status="NOT_CONFIGURED", sqlstate=None)
        if dsn:
            # Same conservative URL/TLS parser as existing research runner.
            direct = direct_candidate(dsn)
            row["direct_variant_available"] = direct is not None
            if direct is None:
                row["read_status"] = "UNVERIFIED_ENDPOINT_OR_TLS"
            else:
                try:
                    result = check(dsn)
                    state = result.get("read_status")
                    row["read_status"] = state if state in ("READ_OK","READ_UNVERIFIED","READ_OR_CONNECT_FAILED") else "READ_UNVERIFIED"
                    code = result.get("sqlstate")
                    row["sqlstate"] = code if isinstance(code,str) and re.fullmatch("[0-9A-Z]{5}",code) else None
                except Exception as exc:
                    row.update(read_status="READ_OR_CONNECT_FAILED",sqlstate=error_code(exc))
        rows.append(row)
    return dict(scope=group, rows=rows, **SAFE)

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("research","collection"):
        raise SystemExit("AUDIT_SCOPE")
    if (os.getenv("GITHUB_REPOSITORY") != "malmalll40-collab/nova-ai-trading-v3" or
        os.getenv("GITHUB_REF") != "refs/heads/main" or
        os.getenv("GITHUB_EVENT_NAME") not in ("push","workflow_dispatch") or
        os.getenv("GITHUB_RUN_ATTEMPT") != "1"):
        raise SystemExit("TRUSTED_MAIN")
    print("NOVA_DB_CONNECTION_AUDIT", json.dumps(audit(sys.argv[1]),allow_nan=False), flush=True)
