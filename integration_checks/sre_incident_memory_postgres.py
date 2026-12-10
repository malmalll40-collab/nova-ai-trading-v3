"""Only disposable CI DB: check role isolation and immutable readback."""
import psycopg
from pathlib import Path
from nova_sre_incident_memory import store,read,TABLE
ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
WRITER="postgresql://nova_sre_writer:local_test_only@127.0.0.1:5432/nova_research"
def main():
    with psycopg.connect(ADMIN,autocommit=True) as c:
        c.execute("CREATE ROLE nova_sre_writer LOGIN NOINHERIT PASSWORD 'local_test_only'")
        c.execute(Path("research_sre_incident_store_v1.sql").read_text())
    db=lambda:psycopg.connect(WRITER)
    assert store(db,"KRX_STAGE_20261209")["state"]=="CASE_INSERT_READBACK_OK"
    assert store(db,"KRX_STAGE_20261209")["state"]=="EXISTING_CASE_READBACK_OK"
    assert store(db,"KIS_LEGACY_20261211")["state"]=="CASE_INSERT_READBACK_OK"
    assert len(read(db))==2
    for sql in (f"DELETE FROM {TABLE}",f"UPDATE {TABLE} SET digest=digest",f"TRUNCATE {TABLE}","CREATE TABLE nova_sre_incident_v1.unauthorized(x int)"):
        try:
            with db() as c:c.execute(sql)
        except psycopg.errors.InsufficientPrivilege:pass
        else:raise AssertionError("unexpected privilege")
    print("SRE_INCIDENT_MEMORY_POSTGRES_IMMUTABLE_OK")
if __name__=="__main__":main()
