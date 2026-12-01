"""Disposable PostgreSQL test, no real provider or Neon access."""
from datetime import timedelta
from pathlib import Path
import psycopg
from psycopg.types.json import Jsonb
from research_energy_pro.late_history_recovery import run,DAY,SOURCE_RUN,START,END,ORIGINAL_CLAIM,EXPECTED
from research_v30.forward_krx_daily import MARKETS,PublicationPending
from research_v30.volume_daily_stage import collect,verify
ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
ROLE="postgresql://nova_volume_collector:local_recovery_only@127.0.0.1:5432/nova_research"

def main():
    with psycopg.connect(ADMIN) as c:
        c.execute("CREATE ROLE nova_volume_collector LOGIN PASSWORD 'local_recovery_only'")
        c.execute("CREATE SCHEMA nova_volume_stage")
        c.execute("CREATE SCHEMA nova_energy_pro_draft")
        c.execute("CREATE TABLE nova_volume_stage.collection_attempt(day date PRIMARY KEY,claimed_at timestamptz NOT NULL)")
        c.execute("CREATE TABLE nova_volume_stage.window_attempt(day date,attempt_no integer,state text,finished_at timestamptz,PRIMARY KEY(day,attempt_no))")
        c.execute("CREATE TABLE nova_volume_stage.snapshot(day date PRIMARY KEY,digest text NOT NULL,inventory_verified boolean NOT NULL DEFAULT false)")
        c.execute("CREATE TABLE nova_volume_stage.stock(day date REFERENCES nova_volume_stage.snapshot(day),code text,market text,payload jsonb,PRIMARY KEY(day,code))")
        c.execute("CREATE TABLE nova_volume_stage.market_index(day date REFERENCES nova_volume_stage.snapshot(day),market text,payload jsonb,PRIMARY KEY(day,market))")
        c.execute("CREATE TABLE nova_energy_pro_draft.daily_draft(day date PRIMARY KEY)")
        c.execute("GRANT USAGE ON SCHEMA nova_volume_stage,nova_energy_pro_draft TO nova_volume_collector")
        c.execute("GRANT SELECT ON ALL TABLES IN SCHEMA nova_volume_stage,nova_energy_pro_draft TO nova_volume_collector")
        c.execute("GRANT INSERT(day,digest) ON nova_volume_stage.snapshot TO nova_volume_collector")
        c.execute("GRANT INSERT ON nova_volume_stage.stock,nova_volume_stage.market_index TO nova_volume_collector")
        c.execute("INSERT INTO nova_volume_stage.collection_attempt VALUES(%s,%s)",(DAY,ORIGINAL_CLAIM))
        for n,state,finished in EXPECTED:c.execute("INSERT INTO nova_volume_stage.window_attempt VALUES(%s,%s,%s,%s)",(DAY,n,state,finished))
    with psycopg.connect(ADMIN,autocommit=True) as c:
        c.execute(Path("research_energy_pro/late_history_recovery.sql").read_text())
    calls=[]
    def request(endpoint,day,key):
        for i,(m,(st,ix,name)) in enumerate(MARKETS.items()):
            if endpoint==st:return [dict(BAS_DD=day,MKT_NM=m,ISU_CD=f"{i+1:06}",TDD_CLSPRC="100",CMPPREVDD_PRC="0",TDD_OPNPRC="100",TDD_HGPRC="100",TDD_LWPRC="100",ACC_TRDVOL="100",ACC_TRDVAL="10000",MKTCAP="100000",LIST_SHRS="1000")]
            if endpoint==ix:return [dict(BAS_DD=day,IDX_NM=name,CLSPRC_IDX="1000.1")]
        raise AssertionError("unexpected endpoint")
    def ready(day,key):
        calls.append("ready");return collect(day,key,request=request)
    def pending(day,key):
        calls.append("pending");raise PublicationPending("synthetic")
    def go(now,provider=ready):
        return run(lambda:psycopg.connect(ROLE),"synthetic",provider,verify,PublicationPending,Jsonb,clock=lambda c:now)
    assert go(START-timedelta(seconds=1))["status"]=="LATE_HISTORY_BLOCKED"
    assert go(END)["status"]=="LATE_HISTORY_BLOCKED"
    assert go(START,pending)["status"]=="PUBLICATION_PENDING"
    assert go(START)["status"]=="LATE_HISTORY_BLOCKED" and calls==["pending"]
    with psycopg.connect(ADMIN) as c:
        assert c.execute("SELECT state FROM nova_volume_stage.late_history_recovery").fetchone()==("PUBLICATION_PENDING",)
        # Reset only disposable local fixture to exercise the alternate success path.
        c.execute("DELETE FROM nova_volume_stage.late_history_recovery")
    result=go(START)
    assert result["status"]=="LATE_HISTORICAL_READBACK_OK" and result["stock_rows"]==2 and result["index_rows"]==2
    assert go(START)["status"]=="EXISTING_SNAPSHOT_READBACK_OK"
    assert calls==["pending","ready"]
    with psycopg.connect(ADMIN) as c:
        assert c.execute("SELECT source_run,state FROM nova_volume_stage.late_history_recovery").fetchone()==(SOURCE_RUN,"COMMITTED")
        assert c.execute("SELECT claimed_at FROM nova_volume_stage.collection_attempt").fetchone()==(ORIGINAL_CLAIM,)
        assert c.execute("SELECT attempt_no,state,finished_at FROM nova_volume_stage.window_attempt ORDER BY attempt_no").fetchall()==EXPECTED
        assert c.execute("SELECT count(*) FROM nova_energy_pro_draft.daily_draft").fetchone()==(0,)
    with psycopg.connect(ROLE) as c:
        assert c.execute("SELECT has_table_privilege(current_user,'nova_volume_stage.late_history_recovery','DELETE'),has_column_privilege(current_user,'nova_volume_stage.late_history_recovery','claimed_at','INSERT'),has_column_privilege(current_user,'nova_volume_stage.late_history_recovery','source_run','UPDATE')").fetchone()==(False,False,False)
    print("LATE_HISTORY_POSTGRES_OK; synthetic provider only; no draft or original ledger changes")
if __name__=="__main__":main()
