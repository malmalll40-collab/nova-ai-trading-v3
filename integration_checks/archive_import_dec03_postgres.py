"""Isolated Postgres tests: append, idempotence, rollback, failed-attempt preservation."""
import hashlib
import psycopg
from research_energy_pro.archive_import_dec03 import insert_verified, ISO, DAY
from research_v30.volume_daily_stage import canonical

ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
ROLE="postgresql://nova_volume_collector:local_test_only@127.0.0.1:5432/nova_research"
def main():
    with psycopg.connect(ADMIN) as c:
        c.execute("CREATE ROLE nova_volume_collector LOGIN PASSWORD 'local_test_only'")
        c.execute("CREATE SCHEMA nova_volume_stage")
        c.execute("CREATE SCHEMA nova_energy_pro_draft")
        c.execute("CREATE TABLE nova_energy_pro_draft.daily_draft(day date PRIMARY KEY)")
        c.execute("CREATE TABLE nova_volume_stage.snapshot(day date PRIMARY KEY,digest text NOT NULL,inventory_verified boolean NOT NULL DEFAULT false)")
        c.execute("CREATE TABLE nova_volume_stage.stock(day date REFERENCES nova_volume_stage.snapshot(day),code text,market text,payload jsonb,PRIMARY KEY(day,code))")
        c.execute("CREATE TABLE nova_volume_stage.market_index(day date REFERENCES nova_volume_stage.snapshot(day),market text,payload jsonb,PRIMARY KEY(day,market))")
        c.execute("CREATE TABLE nova_volume_stage.window_attempt(day date,attempt_no integer,state text,PRIMARY KEY(day,attempt_no))")
        c.execute("INSERT INTO nova_volume_stage.window_attempt VALUES(%s,1,'PUBLICATION_PENDING'),(%s,2,'PUBLICATION_PENDING')",(ISO,ISO))
        c.execute("GRANT USAGE ON SCHEMA nova_volume_stage,nova_energy_pro_draft TO nova_volume_collector")
        c.execute("GRANT SELECT ON ALL TABLES IN SCHEMA nova_volume_stage,nova_energy_pro_draft TO nova_volume_collector")
        c.execute("GRANT INSERT(day,digest) ON nova_volume_stage.snapshot TO nova_volume_collector")
        c.execute("GRANT INSERT(day,code,market,payload) ON nova_volume_stage.stock TO nova_volume_collector")
        c.execute("GRANT INSERT(day,market,payload) ON nova_volume_stage.market_index TO nova_volume_collector")
    s=[dict(BAS_DD=DAY,market=m,ISU_CD=str(i).zfill(6)) for i,m in enumerate(("KOSDAQ","KOSPI"),1)]
    z=[dict(day=DAY,market=m,close="100") for m in ("KOSDAQ","KOSPI")]
    def go(rows,idx):
        d=hashlib.sha256(canonical({"stocks":rows,"indices":idx}).encode()).hexdigest()
        return insert_verified(lambda:psycopg.connect(ROLE),rows,idx,d,expected_digest=d,expected_count=2)
    def blocked(fn):
        try:
            fn()
        except (ValueError,psycopg.Error):
            return
        raise AssertionError("expected block")
    blocked(lambda:go([s[0],s[0]],z))
    with psycopg.connect(ADMIN) as c:
        assert c.execute("SELECT count(*) FROM nova_volume_stage.snapshot").fetchone()[0]==0
        assert c.execute("SELECT count(*) FROM nova_volume_stage.stock").fetchone()[0]==0
        c.execute("INSERT INTO nova_energy_pro_draft.daily_draft VALUES(%s)",(ISO,))
    blocked(lambda:go(s,z))
    with psycopg.connect(ADMIN) as c:
        c.execute("DELETE FROM nova_energy_pro_draft.daily_draft")
    assert go(s,z)["status"]=="HISTORICAL_ARCHIVE_IMPORT_READBACK_OK"
    assert go(s,z)["status"]=="EXISTING_SNAPSHOT_READBACK_OK"
    blocked(lambda:go(s,[dict(z[0],close="101"),z[1]]))
    with psycopg.connect(ADMIN) as c:
        assert c.execute("SELECT count(*) FROM nova_volume_stage.stock").fetchone()[0]==2
        assert c.execute("SELECT count(*) FROM nova_volume_stage.market_index").fetchone()[0]==2
        assert c.execute("SELECT state FROM nova_volume_stage.window_attempt ORDER BY attempt_no").fetchall()==[("PUBLICATION_PENDING",),("PUBLICATION_PENDING",)]
        assert c.execute("SELECT count(*) FROM nova_energy_pro_draft.daily_draft").fetchone()[0]==0
    print("ARCHIVE_IMPORT_POSTGRES_ATOMIC_IDEMPOTENT_OK")
if __name__=="__main__":
    main()
