"""Explicit, read-only activation preflight for the private paper account.

No automatic invocation, credential output, database writes, or activation.
Run only in a trusted environment with the intended server credentials.
"""
import json
import os
from hmac import compare_digest

from nova_paper_cloud_ledger import identity

PERMISSIONS = """
SELECT current_user = 'nova_paper_writer'
       AND current_database() = 'nova_paper'
       AND current_setting('transaction_read_only') = 'on'
       AND NOT (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
                OR r.rolreplication OR r.rolbypassrls)
       AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = r.oid)
       AND has_schema_privilege(current_user, 'nova_paper_v1', 'USAGE')
       AND NOT has_schema_privilege(current_user, 'nova_paper_v1', 'CREATE')
       AND has_table_privilege(current_user, 'nova_paper_v1.account', 'SELECT')
       AND has_table_privilege(current_user, 'nova_paper_v1.event', 'SELECT')
       AND has_column_privilege(current_user, 'nova_paper_v1.account', 'account_id', 'INSERT')
       AND has_column_privilege(current_user, 'nova_paper_v1.account', 'config', 'INSERT')
       AND has_column_privilege(current_user, 'nova_paper_v1.event', 'account_id', 'INSERT')
       AND has_column_privilege(current_user, 'nova_paper_v1.event', 'seq', 'INSERT')
       AND has_column_privilege(current_user, 'nova_paper_v1.event', 'event_id', 'INSERT')
       AND has_column_privilege(current_user, 'nova_paper_v1.event', 'body', 'INSERT')
       AND NOT has_column_privilege(current_user, 'nova_paper_v1.account', 'stored_at', 'INSERT')
       AND NOT has_column_privilege(current_user, 'nova_paper_v1.event', 'stored_at', 'INSERT')
       AND NOT has_any_column_privilege(current_user, 'nova_paper_v1.account', 'UPDATE')
       AND NOT has_any_column_privilege(current_user, 'nova_paper_v1.event', 'UPDATE')
       AND NOT has_table_privilege(current_user, 'nova_paper_v1.account', 'DELETE,TRUNCATE,TRIGGER')
       AND NOT has_table_privilege(current_user, 'nova_paper_v1.event', 'DELETE,TRUNCATE,TRIGGER')
FROM pg_roles r WHERE r.rolname = current_user
"""


def result(state):
    return dict(state=state, virtual_only=True, orders_enabled=False,
                db_write=False, provider_calls=0, activation_authorized=False)


def configured(env):
    if env.get("NOVA_PAPER_CLOUD_ENABLED", "0") != "0":
        return "DISABLE_BEFORE_PREFLIGHT", None
    token = env.get("NOVA_PAPER_OWNER_TOKEN", "")
    access = env.get("NOVA_ACCESS_TOKEN", "")
    aid = env.get("NOVA_PAPER_OWNER_ACCOUNT_ID", "")
    dsn = env.get("NOVA_PAPER_CLOUD_DSN", "")
    if not 32 <= len(token) <= 256 or len(access) < 16 or not dsn:
        return "CONFIG_MISSING", None
    if compare_digest(token.encode("utf-8"), access.encode("utf-8")):
        return "CONFIG_REUSED_TOKEN", None
    try:
        from psycopg.conninfo import conninfo_to_dict
        identity(aid)
        opts = conninfo_to_dict(dsn)
        if (opts.get("dbname") != "nova_paper"
                or opts.get("user") != "nova_paper_writer"
                or opts.get("sslmode") not in ("require", "verify-ca", "verify-full")
                or not opts.get("password")
                or not opts.get("host")):
            raise ValueError()
    except Exception:
        return "CONFIG_INVALID", None
    return "CONFIG_OK", dsn


def run(env=None, *, connect=None):
    state, dsn = configured(os.environ if env is None else env)
    if dsn is None:
        return result(state)
    try:
        if connect is None:
            from psycopg import connect
        with connect(dsn, connect_timeout=5) as db:
            db.execute("SET TRANSACTION READ ONLY")
            db.execute("SET LOCAL statement_timeout='5s'")
            if db.execute(PERMISSIONS).fetchone() != (True,):
                return result("WRITER_SCOPE_BLOCKED")
            db.execute("SELECT 1 FROM nova_paper_v1.account LIMIT 1").fetchall()
            db.execute("SELECT 1 FROM nova_paper_v1.event LIMIT 1").fetchall()
        return result("READ_ONLY_READY")
    except Exception:
        return result("DATABASE_UNAVAILABLE")


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if report["state"] == "READ_ONLY_READY" else 1)
