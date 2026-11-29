"""Disposable PostgreSQL CI only; never connects to a remote DB."""
import os
from pathlib import Path
import psycopg

DSN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_ci"
P="NOVA-VOLUME-PERSISTENCE-FORWARD-20261129-01"
T="nova_volume_forward.receipts"

def main():
    if os.environ.get("NOVA_TEST_POSTGRES_DSN") != DSN:
        raise SystemExit("Refusing non-CI database")
    with psycopg.connect(DSN,connect_timeout=5,autocommit=True) as c:
        c.execute(Path("research_v30/volume_persistence_neon_schema.sql").read_text())
        with c.transaction():
            c.execute("CREATE ROLE volume_ci_writer NOLOGIN")
            c.execute("GRANT USAGE ON SCHEMA nova_volume_forward TO volume_ci_writer")
            c.execute(f"GRANT SELECT ON {T} TO volume_ci_writer")
            c.execute(f"GRANT INSERT(protocol,seq,signal_day,previous,receipt,payload) ON {T} TO volume_ci_writer")
            c.execute("SET LOCAL ROLE volume_ci_writer")
            def insert(seq,day,prev,digest):
                c.execute(f"INSERT INTO {T}(protocol,seq,signal_day,previous,receipt,payload) VALUES (%s,%s,%s,%s,%s,%s)",(P,seq,day,prev,digest,"{}"))
            def rejects(fn,exception):
                try:
                    with c.transaction():
                        fn()
                except exception:
                    return
                raise AssertionError("Unexpected acceptance")
            rejects(lambda:insert(0,"2026-12-01","a"*64,"b"*64),psycopg.errors.RaiseException)
            insert(-1,None,None,"a"*64)
            rejects(lambda:insert(0,"2026-12-01","c"*64,"b"*64),psycopg.errors.RaiseException)
            insert(0,"2026-12-01","a"*64,"b"*64)
            rejects(lambda:insert(1,"2026-12-01","b"*64,"c"*64),psycopg.errors.RaiseException)
            rejects(lambda:insert(2,"2026-12-03","b"*64,"d"*64),psycopg.errors.RaiseException)
            insert(1,"2026-12-02","b"*64,"c"*64)
            assert c.execute(f"SELECT count(*) FROM {T} WHERE received_at IS NOT NULL").fetchone()==(3,)
            for sql in (f"UPDATE {T} SET payload='changed'",f"DELETE FROM {T}",f"TRUNCATE {T}",f"INSERT INTO {T}(protocol,seq,signal_day,previous,receipt,payload,received_at) VALUES ('{P}',2,'2026-12-03','{'c'*64}','{'d'*64}','{{}}',now())"):
                rejects(lambda:c.execute(sql),psycopg.errors.InsufficientPrivilege)
            c.execute("RESET ROLE")
            for sql in (f"UPDATE {T} SET payload='changed'",f"DELETE FROM {T}",f"TRUNCATE {T}"):
                rejects(lambda:c.execute(sql),psycopg.errors.RaiseException)
    print("Volume receipt schema: chain, chronology, writer privilege and mutation guards passed")
if __name__=="__main__":main()
