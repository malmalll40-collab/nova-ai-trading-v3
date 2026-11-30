"""Disposable local PostgreSQL integration; never uses production credentials."""
from datetime import timedelta
import psycopg
from psycopg.types.json import Jsonb
from research_energy_pro.publication_recovery import _recover, DAY, ORIGINAL_CLAIM, SOURCE_RUN
from research_v30.forward_krx_daily import MARKETS, PublicationPending
from research_v30.volume_daily_stage import collect, verify

ADMIN = "postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
ROLE = "postgresql://nova_volume_collector:local_recovery_only@127.0.0.1:5432/nova_research"

def main():
    with psycopg.connect(ADMIN) as c:
        c.execute("CREATE ROLE nova_volume_collector LOGIN PASSWORD 'local_recovery_only'")
        c.execute("CREATE SCHEMA nova_volume_stage")
        c.execute("CREATE TABLE nova_volume_stage.collection_attempt(day date PRIMARY KEY,claimed_at timestamptz NOT NULL)")
        c.execute("CREATE TABLE nova_volume_stage.snapshot(day date PRIMARY KEY,digest text NOT NULL,inventory_verified boolean NOT NULL DEFAULT false)")
        c.execute("CREATE TABLE nova_volume_stage.stock(day date REFERENCES nova_volume_stage.snapshot(day),code text,market text,payload jsonb,PRIMARY KEY(day,code))")
        c.execute("CREATE TABLE nova_volume_stage.market_index(day date REFERENCES nova_volume_stage.snapshot(day),market text,payload jsonb,PRIMARY KEY(day,market))")
        c.execute("""CREATE TABLE nova_volume_stage.publication_recovery(
            day date REFERENCES nova_volume_stage.collection_attempt(day),
            attempt_no integer CHECK (attempt_no BETWEEN 1 AND 2),
            source_run text NOT NULL CHECK (source_run = '46530094760'),
            state text NOT NULL CHECK (state IN ('CLAIMED','PUBLICATION_PENDING','UNCERTAIN','COMMITTED')),
            claimed_at timestamptz NOT NULL DEFAULT now(),finished_at timestamptz,
            PRIMARY KEY(day,attempt_no), CHECK (day=DATE '2026-11-30'),
            CHECK ((state='CLAIMED')=(finished_at IS NULL)))""")
        c.execute("GRANT USAGE ON SCHEMA nova_volume_stage TO nova_volume_collector")
        c.execute("GRANT SELECT ON ALL TABLES IN SCHEMA nova_volume_stage TO nova_volume_collector")
        c.execute("GRANT INSERT ON nova_volume_stage.snapshot,nova_volume_stage.stock,nova_volume_stage.market_index,nova_volume_stage.publication_recovery TO nova_volume_collector")
        c.execute("GRANT UPDATE (state,finished_at) ON nova_volume_stage.publication_recovery TO nova_volume_collector")
        c.execute("INSERT INTO nova_volume_stage.collection_attempt VALUES(%s,%s)",(DAY,ORIGINAL_CLAIM))
    calls=[]
    def db():
        return psycopg.connect(ROLE)
    def pending(day,key):
        calls.append("pending")
        raise PublicationPending("synthetic")
    def request(endpoint,day,key):
        for i,(m,(st,ix,name)) in enumerate(MARKETS.items()):
            if endpoint==st:
                return [dict(BAS_DD=day,MKT_NM=m,ISU_CD=f"{i+1:06}",TDD_CLSPRC="100",CMPPREVDD_PRC="0",TDD_OPNPRC="100",TDD_HGPRC="100",TDD_LWPRC="100",ACC_TRDVOL="100",ACC_TRDVAL="10000",MKTCAP="100000",LIST_SHRS="1000")]
            if endpoint==ix:
                return [dict(BAS_DD=day,IDX_NM=name,CLSPRC_IDX="1000.1")]
        raise AssertionError("unexpected endpoint")
    def ready(day,key):
        calls.append("ready")
        return collect(day,key,request=request)
    def run(provider):
        return _recover(db,"synthetic",provider,verify,PublicationPending,Jsonb)
    assert run(pending)["status"]=="PUBLICATION_PENDING"
    assert run(ready)["status"]=="RECOVERY_BLOCKED_BY_LEDGER"
    assert calls==["pending"]
    with psycopg.connect(ADMIN) as c:
        c.execute("UPDATE nova_volume_stage.publication_recovery SET finished_at=now()-interval '3 hours' WHERE day=%s AND attempt_no=1",(DAY,))
    result=run(ready)
    assert result["status"]=="HISTORICAL_RECOVERY_READBACK_OK"
    assert result["stock_rows"]==2 and result["index_rows"]==2
    assert run(ready)["status"]=="EXISTING_SNAPSHOT_READBACK_OK"
    assert calls==["pending","ready"]
    with psycopg.connect(ADMIN) as c:
        assert c.execute("SELECT claimed_at FROM nova_volume_stage.collection_attempt").fetchone()[0]==ORIGINAL_CLAIM
        assert c.execute("SELECT attempt_no,state,source_run FROM nova_volume_stage.publication_recovery ORDER BY attempt_no").fetchall()==[(1,"PUBLICATION_PENDING",SOURCE_RUN),(2,"COMMITTED",SOURCE_RUN)]
        assert c.execute("SELECT count(*) FROM nova_volume_stage.stock").fetchone()[0]==2
    print("LOCAL_POSTGRES_RECOVERY_OK: durable claims, cooldown, readback, original claim retained; synthetic provider only")
if __name__=="__main__":
    main()
