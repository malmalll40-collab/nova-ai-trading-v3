"""Disposable local PostgreSQL CI test for the historical stage collector."""
import os
import psycopg
from pathlib import Path
from research_v30.volume_daily_stage import _stage_transaction, MARKETS

ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_ci"
TEST="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
DDL="""
CREATE SCHEMA nova_volume_stage;
CREATE TABLE nova_volume_stage.snapshot (
 day date PRIMARY KEY, digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
 received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 inventory_verified boolean NOT NULL DEFAULT false CHECK(NOT inventory_verified));
CREATE TABLE nova_volume_stage.stock (
 day date NOT NULL REFERENCES nova_volume_stage.snapshot(day), code text NOT NULL,
 market text NOT NULL CHECK(market IN ('KOSPI','KOSDAQ')), payload jsonb NOT NULL,
 PRIMARY KEY(day,code));
CREATE TABLE nova_volume_stage.market_index (
 day date NOT NULL REFERENCES nova_volume_stage.snapshot(day),
 market text NOT NULL CHECK(market IN ('KOSPI','KOSDAQ')),
 payload jsonb NOT NULL, PRIMARY KEY(day,market));
"""
def main():
    if os.getenv("NOVA_TEST_POSTGRES_DSN")!=ADMIN:
        raise SystemExit("refusing non-CI environment")
    with psycopg.connect(ADMIN,autocommit=True) as c:
        c.execute("CREATE DATABASE nova_research")
    with psycopg.connect(TEST,autocommit=True) as c:
        c.execute(DDL)
        c.execute(Path("research_v30/volume_daily_stage_setup.sql").read_text())
        c.execute("CREATE ROLE nova_stage_ci_writer NOLOGIN")
        c.execute("GRANT USAGE ON SCHEMA nova_volume_stage TO nova_stage_ci_writer")
        for table,cols in (("snapshot","day,digest"),("stock","day,code,market,payload"),("market_index","day,market,payload"),("collection_attempt","day")):
            c.execute(f"GRANT SELECT ON nova_volume_stage.{table} TO nova_stage_ci_writer")
            c.execute(f"GRANT INSERT ({cols}) ON nova_volume_stage.{table} TO nova_stage_ci_writer")
    def connection():
        c=psycopg.connect(TEST,autocommit=True)
        c.execute("SET ROLE nova_stage_ci_writer")
        c.autocommit=False
        return c
    calls=[]
    def request(endpoint,day,key):
        calls.append((endpoint,day))
        for i,(m,(st,ix,name)) in enumerate(MARKETS.items()):
            if endpoint==st:
                return [dict(BAS_DD=day,MKT_NM=m,ISU_CD=f"{i+1:06}",TDD_CLSPRC="100",CMPPREVDD_PRC="0",TDD_OPNPRC="100",TDD_HGPRC="100",TDD_LWPRC="100",ACC_TRDVOL="100",ACC_TRDVAL="10000",MKTCAP="100000",LIST_SHRS="1000")]
            if endpoint==ix:
                return [dict(BAS_DD=day,IDX_NM=name,CLSPRC_IDX="1000.1")]
        raise AssertionError("unexpected endpoint")
    def run(day,iso,req=request):
        return _stage_transaction(day,iso,"synthetic",connection,req)
    r=run("20261127","2026-11-27")
    assert r["status"]=="HISTORICAL_STAGE_COMMIT_READBACK_OK" and r["stock_rows"]==2 and r["index_rows"]==2
    assert len(calls)==4 and not r["prospective_activation"]
    again=run("20261127","2026-11-27")
    assert again["status"]=="EXISTING_SNAPSHOT_READBACK_OK" and again["payload_sha256"]==r["payload_sha256"] and len(calls)==4
    def failing(*args):
        calls.append(("failure",args[1]))
        raise RuntimeError("synthetic provider interruption")
    try:
        run("20261130","2026-11-30",failing)
    except RuntimeError:
        pass
    else:
        raise AssertionError("provider failure accepted")
    assert run("20261130","2026-11-30")["status"]=="PRIOR_ATTEMPT_EXISTS_NO_RETRY" and len(calls)==5
    with connection() as c:
        assert c.execute("SELECT count(*) FROM nova_volume_stage.snapshot").fetchone()==(1,)
        assert c.execute("SELECT count(*) FROM nova_volume_stage.collection_attempt").fetchone()==(2,)
        for sql in ("UPDATE nova_volume_stage.snapshot SET digest='changed'","DELETE FROM nova_volume_stage.stock","TRUNCATE nova_volume_stage.collection_attempt"):
            try:
                with c.transaction():
                    c.execute(sql)
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError("writer mutation allowed")
    print("Daily stage transaction integration passed: commit/readback, idempotency, failure claim, restricted writer")
if __name__=="__main__":
    main()
