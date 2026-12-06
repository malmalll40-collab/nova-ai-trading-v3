"""CI-only PostgreSQL integration test; no provider calls."""
import os
from urllib.parse import urlsplit
import psycopg
from forward_shadow import daily_archive as a, etf_daily as e

def main():
    dsn=os.environ['NOVA_TEST_POSTGRES_DSN']
    u=urlsplit(dsn)
    assert u.hostname=='127.0.0.1' and u.path=='/nova_ci' and u.username=='nova_ci'
    assert a.ETF_ADMISSION_LOCK==e.LOCK
    with psycopg.connect(dsn) as x, psycopg.connect(dsn) as y:
        with x.cursor() as c:
            a.setup(c);e.setup(c)
            c.execute(f'SELECT count(*) FROM {a.NS}.run')
            assert c.fetchone()==(0,)
            c.execute(f'SELECT count(*) FROM {e.NS}.attempt')
            assert c.fetchone()==(0,)
        x.commit()
        with x.cursor() as c,y.cursor() as d:
            # Stock holds mutex before durable RUNNING record.
            assert a.collection_clear(c)
            d.execute('SELECT pg_try_advisory_xact_lock(%s)',(e.LOCK,))
            assert d.fetchone()==(False,)
            y.rollback()
            c.execute(f"INSERT INTO {a.NS}.run(slot,identity,status) VALUES('ci-stock','ci-stock','RUNNING')")
            x.commit()
            d.execute('SELECT pg_try_advisory_xact_lock(%s)',(e.LOCK,))
            assert d.fetchone()==(True,)
            d.execute(f"SELECT 1 FROM {a.NS}.run WHERE status='RUNNING' LIMIT 1")
            assert d.fetchone()==(1,)
            y.rollback()
            assert not a.collection_clear(c)
            x.rollback()
            c.execute(f"UPDATE {a.NS}.run SET status='COMPLETE' WHERE slot='ci-stock'")
            x.commit()
            # ETF first: competing stock cannot pass before or after claim commit.
            d.execute('SELECT pg_try_advisory_xact_lock(%s)',(e.LOCK,))
            assert d.fetchone()==(True,)
            assert not a.collection_clear(c)
            x.rollback()
            d.execute(f"INSERT INTO {e.NS}.attempt(session_day,identity,target_day,state) VALUES('20261207','ci-etf','20261126','CLAIMED')")
            y.commit()
            assert not a.collection_clear(c)
            x.rollback()
            d.execute(f"UPDATE {e.NS}.attempt SET state='STORED' WHERE identity='ci-etf'")
            y.commit()
            assert a.collection_clear(c)
            x.rollback()
        print('KRX_ETF_MUTUAL_ADMISSION_POSTGRES_OK')

if __name__=='__main__':main()
