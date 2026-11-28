"""CI-only check: never connect to production or a remote database."""
import os
from pathlib import Path
import psycopg

def main():
    dsn=os.environ.get('NOVA_TEST_POSTGRES_DSN')
    if dsn!='postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_ci':
        raise SystemExit('refusing non-CI DSN')
    sql=Path('research_v30/forward_neon_schema.sql').read_text()
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute(sql)
        c.execute('CREATE ROLE nova_forward_ci_writer NOLOGIN')
        c.execute('GRANT USAGE ON SCHEMA nova_forward_research TO nova_forward_ci_writer')
        c.execute('GRANT SELECT ON nova_forward_research.receipts TO nova_forward_ci_writer')
        c.execute('GRANT INSERT (protocol,seq,previous,receipt,payload) ON nova_forward_research.receipts TO nova_forward_ci_writer')
        c.execute('SET LOCAL ROLE nova_forward_ci_writer')
        c.execute('INSERT INTO nova_forward_research.receipts(protocol,seq,previous,receipt,payload) VALUES (%s,-1,NULL,%s,%s)',('ci','a'*64,'{}'))
        assert c.execute('SELECT receipt,received_at IS NOT NULL FROM nova_forward_research.receipts WHERE protocol=%s',('ci',)).fetchone()==('a'*64,True)
        for sql in ("UPDATE nova_forward_research.receipts SET payload='changed'", "DELETE FROM nova_forward_research.receipts", "TRUNCATE nova_forward_research.receipts", "INSERT INTO nova_forward_research.receipts(protocol,seq,previous,receipt,payload,received_at) VALUES ('ci',0,'"+'a'*64+"','"+'b'*64+"','{}',now())"):
            try:
                with c.transaction():
                    c.execute(sql)
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError('unexpected writer privilege')
        c.execute('RESET ROLE')
        for sql in ("UPDATE nova_forward_research.receipts SET payload='changed'", "DELETE FROM nova_forward_research.receipts", "TRUNCATE nova_forward_research.receipts"):
            try:
                with c.transaction():
                    c.execute(sql)
            except psycopg.errors.RaiseException:
                pass
            else:
                raise AssertionError('mutation trigger failed')
        c.rollback()
    print('CI receipt schema: insert/readback, restricted timestamp, writer and trigger mutation guards passed')
if __name__=='__main__': main()
