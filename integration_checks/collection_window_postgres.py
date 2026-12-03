"""Offline PostgreSQL integration with synthetic clock and provider."""
from datetime import datetime,timedelta
import psycopg
from psycopg.types.json import Jsonb
from research_energy_pro.collection_window import run,KST
from research_v30.forward_krx_daily import MARKETS,PublicationPending
from research_v30.volume_daily_stage import collect,verify

ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
ROLE="postgresql://nova_volume_collector:local_test_only@127.0.0.1:5432/nova_research"
DAYS=["2026-12-01","2026-12-02","2026-12-03","2026-12-04","2026-12-07"]
def main():
    with psycopg.connect(ADMIN) as c:
        c.execute("CREATE ROLE nova_volume_collector LOGIN PASSWORD 'local_test_only'")
        c.execute("CREATE SCHEMA nova_volume_stage")
        c.execute("CREATE TABLE nova_volume_stage.collection_attempt(day date PRIMARY KEY,claimed_at timestamptz NOT NULL DEFAULT now())")
        c.execute("CREATE TABLE nova_volume_stage.snapshot(day date PRIMARY KEY,digest text NOT NULL,inventory_verified boolean NOT NULL DEFAULT false)")
        c.execute("CREATE TABLE nova_volume_stage.stock(day date REFERENCES nova_volume_stage.snapshot(day),code text,market text,payload jsonb,PRIMARY KEY(day,code))")
        c.execute("CREATE TABLE nova_volume_stage.market_index(day date REFERENCES nova_volume_stage.snapshot(day),market text,payload jsonb,PRIMARY KEY(day,market))")
        c.execute("""CREATE TABLE nova_volume_stage.window_attempt(
            day date NOT NULL REFERENCES nova_volume_stage.collection_attempt(day),
            attempt_no integer NOT NULL CHECK (attempt_no BETWEEN 1 AND 2),
            state text NOT NULL CHECK (state IN ('CLAIMED','PUBLICATION_PENDING','UNCERTAIN','COMMITTED')),
            claimed_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
            PRIMARY KEY(day,attempt_no), CHECK ((state='CLAIMED')=(finished_at IS NULL)))""")
        c.execute("GRANT USAGE ON SCHEMA nova_volume_stage TO nova_volume_collector")
        c.execute("GRANT SELECT ON ALL TABLES IN SCHEMA nova_volume_stage TO nova_volume_collector")
        c.execute("GRANT INSERT(day) ON nova_volume_stage.collection_attempt TO nova_volume_collector")
        c.execute("GRANT INSERT(day,digest) ON nova_volume_stage.snapshot TO nova_volume_collector")
        c.execute("GRANT INSERT(day,code,market,payload) ON nova_volume_stage.stock TO nova_volume_collector")
        c.execute("GRANT INSERT(day,market,payload) ON nova_volume_stage.market_index TO nova_volume_collector")
        c.execute("GRANT INSERT(day,attempt_no,state), UPDATE(state,finished_at) ON nova_volume_stage.window_attempt TO nova_volume_collector")
    calls=[]
    def pending(day,key):
        calls.append("pending")
        raise PublicationPending("synthetic")
    def uncertain(day,key):
        calls.append("uncertain")
        raise RuntimeError("synthetic")
    def provider(endpoint,d,key):
        for i,(m,(st,ix,name)) in enumerate(MARKETS.items()):
            if endpoint==st:
                return [dict(BAS_DD=d,MKT_NM=m,ISU_CD=f"{i+1:06}",TDD_CLSPRC="100",CMPPREVDD_PRC="0",TDD_OPNPRC="100",TDD_HGPRC="100",TDD_LWPRC="100",ACC_TRDVOL="100",ACC_TRDVAL="10000",MKTCAP="100000",LIST_SHRS="1000")]
            if endpoint==ix:
                return [dict(BAS_DD=d,IDX_NM=name,CLSPRC_IDX="1000.1")]
        raise AssertionError("unexpected endpoint")
    def ready(day,key):
        calls.append("ready")
        return collect(day,key,request=provider)
    def go(day,now,fn,first_only=False):
        return run(lambda:psycopg.connect(ROLE),day,DAYS,"synthetic",fn,verify,PublicationPending,Jsonb,clock_reader=lambda c:now,first_only=first_only)
    day=DAYS[0]
    evening=datetime(2026,12,2,8,15,tzinfo=KST)
    morning=datetime(2026,12,2,11,15,tzinfo=KST)
    assert go(day,evening-timedelta(seconds=1),ready)["status"]=="WINDOW_EXPIRED"
    assert go(day,datetime(2026,12,1,22,tzinfo=KST),ready)["status"]=="WINDOW_EXPIRED"
    with psycopg.connect(ADMIN) as c:
        assert c.execute("SELECT count(*) FROM nova_volume_stage.collection_attempt").fetchone()[0]==0
    assert not calls
    assert go(day,evening,pending)["status"]=="PUBLICATION_PENDING"
    with psycopg.connect(ADMIN) as c:
        c.execute("UPDATE nova_volume_stage.window_attempt SET finished_at=%s WHERE day=%s",(evening,day))
        claim=c.execute("SELECT claimed_at FROM nova_volume_stage.collection_attempt WHERE day=%s",(day,)).fetchone()[0]
    assert go(day,evening+timedelta(hours=1),ready)["status"]=="RETRY_BLOCKED"
    got=go(day,morning,ready)
    assert got["status"]=="HISTORICAL_STAGE_COMMIT_READBACK_OK" and got["stock_rows"]==2 and got["index_rows"]==2
    assert go(day,morning,ready)["status"]=="EXISTING_SNAPSHOT_READBACK_OK"
    assert calls==["pending","ready"]
    with psycopg.connect(ADMIN) as c:
        assert c.execute("SELECT claimed_at FROM nova_volume_stage.collection_attempt WHERE day=%s",(day,)).fetchone()[0]==claim
        assert c.execute("SELECT attempt_no,state FROM nova_volume_stage.window_attempt WHERE day=%s ORDER BY attempt_no",(day,)).fetchall()==[(1,"PUBLICATION_PENDING"),(2,"COMMITTED")]
        c.execute("INSERT INTO nova_volume_stage.collection_attempt(day) VALUES(%s)",(DAYS[2],))
    assert go(DAYS[1],datetime(2026,12,3,8,15,tzinfo=KST),uncertain)["status"]=="UNCERTAIN"
    assert go(DAYS[1],datetime(2026,12,3,11,15,tzinfo=KST),ready)["status"]=="RETRY_BLOCKED"
    assert go(DAYS[1],datetime(2026,12,3,0,0,tzinfo=KST),ready,first_only=True)["status"]=="WINDOW_EXPIRED"
    assert go(DAYS[1],datetime(2026,12,3,6,tzinfo=KST),ready)["status"]=="WINDOW_EXPIRED"
    assert go(DAYS[2],datetime(2026,12,4,8,15,tzinfo=KST),ready)["status"]=="LEGACY_CLAIM_REQUIRES_REVIEW"
    assert calls==["pending","ready","uncertain"]
    print("LOCAL_POSTGRES_WINDOW_OK: post-publication, pre-publication no claim, bounded retry, durable retry, readback, fail closed")
if __name__=="__main__":
    main()
