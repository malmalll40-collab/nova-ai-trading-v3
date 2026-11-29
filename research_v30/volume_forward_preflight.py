"""Read-only readiness probe for the volume-persistence protocol.
No DDL, signal insertion, order or automated activation. Never prints secrets.
Run on the dedicated research runtime, not the public web service.
"""
import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from research_v30.forward_krx_daily import fetch, PublicationPending

PROTOCOL="NOVA-VOLUME-PERSISTENCE-FORWARD-20261129-01"
TABLE="nova_volume_forward.receipts"
KST=timezone(timedelta(hours=9))
ENDPOINTS=("sto/stk_bydd_trd","sto/ksq_bydd_trd","idx/kospi_dd_trd","idx/kosdaq_dd_trd")

def krx_probe(day,key,request=fetch):
    if not key:
        return {"status":"NOT_CONFIGURED","requests":0}
    results=[]
    for endpoint in ENDPOINTS:
        try:
            rows=request(endpoint,day,key)
            if not rows or any(x.get("BAS_DD")!=day for x in rows):
                status="DATE_OR_EMPTY_MISMATCH"
            else:
                status="ROWS_RECEIVED"
        except PublicationPending:
            status="PUBLICATION_PENDING"
        except Exception:
            status="PROVIDER_OR_TRANSPORT_FAILED"
        results.append({"endpoint":endpoint,"status":status,
                        "rows":len(rows) if status=="ROWS_RECEIVED" else None})
        if status!="ROWS_RECEIVED":
            break
    return {"status":"ROWS_RECEIVED_UNVERIFIED" if len(results)==4 and all(x["status"]=="ROWS_RECEIVED" for x in results) else "BLOCKED",
            "requests":len(results),"checks":results,"inventory_verified":False}

def db_probe(dsn,connect=None):
    if not dsn:
        return {"status":"NOT_CONFIGURED","write_tested":False}
    try:
        if connect is None:
            import psycopg
            connect=psycopg.connect
        with connect(dsn,connect_timeout=5) as c:
            c.execute("SET TRANSACTION READ ONLY")
            c.execute("SET LOCAL statement_timeout = '5s'")
            row=c.execute("SELECT to_regclass(%s) IS NOT NULL, current_setting('transaction_read_only')", (TABLE,)).fetchone()
            if not row[0]:
                return {"status":"SCHEMA_MISSING","read_connected":True,"write_tested":False}
            row=c.execute("""SELECT
                has_schema_privilege(current_user,'nova_volume_forward','USAGE'),
                has_table_privilege(current_user,%s,'SELECT'),
                has_column_privilege(current_user,%s,'payload','INSERT'),
                has_column_privilege(current_user,%s,'received_at','INSERT'),
                has_table_privilege(current_user,%s,'UPDATE'),
                has_table_privilege(current_user,%s,'DELETE'),
                has_table_privilege(current_user,%s,'TRUNCATE'),
                EXISTS(SELECT 1 FROM pg_class t JOIN pg_namespace n ON n.oid=t.relnamespace
                  WHERE n.nspname='nova_volume_forward' AND t.relname='receipts'
                    AND pg_has_role(current_user,t.relowner,'MEMBER')),
                (SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname=current_user),
                (SELECT count(*) FROM pg_trigger WHERE tgrelid=to_regclass(%s)
                  AND NOT tgisinternal AND tgenabled IN ('O','A')
                  AND tgname IN ('volume_verify_append','volume_no_mutation','volume_no_truncate'))
                """,(TABLE,)*7).fetchone()
            restricted=all(row[:3]) and not any(row[3:9]) and row[9]==3
            count=c.execute("SELECT count(*) FROM nova_volume_forward.receipts WHERE protocol=%s",(PROTOCOL,)).fetchone()[0]
            return {"status":"READ_AND_ROLE_CHECK_OK" if restricted else "ROLE_OR_TRIGGER_CHECK_FAILED",
                    "read_connected":True,"restricted_role_check":bool(restricted),
                    "receipt_rows":count,"write_tested":False}
    except Exception:
        return {"status":"CONNECTION_OR_PERMISSION_FAILED","write_tested":False}

def self_test():
    assert krx_probe("20261127",None)["requests"]==0
    assert db_probe(None)["status"]=="NOT_CONFIGURED"
    def ok(endpoint,day,key):
        return [{"BAS_DD":day}]
    assert krx_probe("20261127","synthetic",ok)["requests"]==4
    def pending(*args):
        raise PublicationPending("synthetic")
    p=krx_probe("20261127","synthetic",pending)
    assert p["requests"]==1 and p["checks"][0]["status"]=="PUBLICATION_PENDING"
    p=krx_probe("20261127","synthetic",lambda *args:[{"BAS_DD":"20261126"}])
    assert p["requests"]==1 and p["checks"][0]["status"]=="DATE_OR_EMPTY_MISMATCH"
    def unavailable(*args,**kwargs):
        raise RuntimeError("synthetic secret must not appear")
    assert db_probe("synthetic",unavailable)=={"status":"CONNECTION_OR_PERMISSION_FAILED","write_tested":False}
    assert krx_probe("20261127","synthetic",unavailable)["checks"][0]["status"]=="PROVIDER_OR_TRANSPORT_FAILED"
    print("Read-only readiness probe synthetic tests passed")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--krx-day",help="YYYYMMDD; explicit one-shot authorized completed-session probe")
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        self_test()
        return
    if a.krx_day:
        try:
            d=datetime.strptime(a.krx_day,"%Y%m%d").date()
        except ValueError:
            p.error("Invalid date")
        if d>=datetime.now(KST).date() or d.weekday()>=5:
            p.error("Use completed weekday session")
    report={"protocol":PROTOCOL,"checked_at_utc":datetime.now(timezone.utc).isoformat(),
            "neon":db_probe(os.getenv("NOVA_VOLUME_RESEARCH_DSN")),
            "krx":krx_probe(a.krx_day,os.getenv("NOVA_KRX_AUTH_KEY")) if a.krx_day else {"status":"NOT_REQUESTED"},
            "activation_authorized":False,"orders_enabled":False,
            "limitations":"Read-only checks do not prove write durability, independent inventory, official calendar, frozen features, external timestamp or scheduler."}
    print(json.dumps(report,indent=2,ensure_ascii=False))

if __name__=="__main__":
    main()
