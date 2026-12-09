"""Disposable local Postgres only; never reads a production connection string."""
from pathlib import Path
from uuid import UUID
import psycopg
import nova_paper_cloud_store as s
ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_ci"
WRITER="postgresql://nova_paper_writer:local_ci_paper_only@127.0.0.1:5432/nova_paper"
A=str(UUID(int=1));B=str(UUID(int=2));E=str(UUID(int=3))
def reject(fn,code):
    try:fn()
    except ValueError as e:assert str(e)==code,(str(e),code)
    else:raise AssertionError("unexpected success")
def main():
    with psycopg.connect(ADMIN,autocommit=True) as db:
        db.execute("CREATE ROLE nova_paper_writer LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'local_ci_paper_only'")
        db.execute("CREATE DATABASE nova_paper")
        db.execute("REVOKE ALL ON DATABASE nova_paper FROM PUBLIC")
        db.execute("GRANT CONNECT ON DATABASE nova_paper TO nova_paper_writer")
    with psycopg.connect(ADMIN.rsplit("/",1)[0]+"/nova_paper") as db:
        db.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        db.execute(Path("research_paper_cloud_v1.sql").read_text())
    reject(lambda:s.create(ADMIN,A,"manual",10000000,15,15),"WRITER_IDENTITY")
    assert s.create(WRITER,A,"atr",10000000,15,15)["version"]==0
    assert s.create(WRITER,B,"sideways",10000000,15,15)["cash"]==10000000
    r=s.append(WRITER,A,0,E,"buy","005930.KS",10,100000)
    assert r["cash"]==8998500 and r["version"]==1
    assert s.append(WRITER,A,0,E,"buy","005930.KS",10,100000)["idempotent"]
    reject(lambda:s.append(WRITER,A,1,E,"buy","005930.KS",11,100000),"IDEMPOTENCY_CONFLICT")
    reject(lambda:s.append(WRITER,A,0,str(UUID(int=4)),"sell","005930.KS",10,110000),"VERSION_CONFLICT")
    reject(lambda:s.append(WRITER,A,1,str(UUID(int=4)),"sell","005930.KS",11,110000),"SHARES")
    assert s.append(WRITER,A,1,str(UUID(int=4)),"sell","005930.KS",10,110000)["equity"]==10096850
    assert s.snapshot(WRITER,B)["version"]==0
    detail=s.detail(WRITER,A)
    assert detail["account"]["strategy"]=="atr" and detail["event_count"]==2
    assert detail["state"]["equity"]==10096850 and not detail["orders_enabled"]
    for sql in ("DELETE FROM nova_paper_v1.event","UPDATE nova_paper_v1.event SET body=body","TRUNCATE nova_paper_v1.event","CREATE TABLE nova_paper_v1.bad(i int)","INSERT INTO nova_paper_v1.account(stored_at) VALUES(now())"):
        try:
            with psycopg.connect(WRITER) as db:db.execute(sql)
        except psycopg.errors.InsufficientPrivilege:pass
        else:raise AssertionError("unexpected privilege")
    print("PAPER_CLOUD_POSTGRES_PASS: independent ledgers, idempotency, version conflict, rollback and limited writer")
if __name__=="__main__":main()
