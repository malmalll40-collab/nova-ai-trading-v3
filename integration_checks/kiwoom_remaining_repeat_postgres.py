"""Local disposable CI DB only: verify separate bounded immutable repeat evidence."""
import os,hashlib,json
from datetime import datetime,timedelta
import psycopg
import nova_kiwoom_remaining_pilot as m
from krx_publication import KST

def main():
    dsn=os.environ['NOVA_TEST_POSTGRES_DSN']
    with psycopg.connect(dsn) as c:
        assert c.execute('SELECT current_database()').fetchone()==('nova_ci',)
        c.execute(f"CREATE TABLE IF NOT EXISTS {m.CLAIMS}(day date,phase text,claimed_at timestamptz,PRIMARY KEY(day,phase))")
        c.execute(f"CREATE TABLE IF NOT EXISTS {m.REPORTS}(day date,phase text,observed_at timestamptz,digest text,body bytea,stored_at timestamptz,PRIMARY KEY(day,phase))")
        now=c.execute('SELECT clock_timestamp()').fetchone()[0].astimezone(KST)
        old=now-timedelta(seconds=120)
        body=json.dumps(dict(depth=dict(state='DEPTH_SNAPSHOT_RESEARCH_ONLY'),trades=dict(state='CONNECTED_INSUFFICIENT_VALID_EVENTS',stream_connected=True))).encode()
        digest=hashlib.sha256(body).hexdigest()
        c.execute(f"INSERT INTO {m.CLAIMS} VALUES(%s,'intraday',%s)",(now.date(),old))
        c.execute(f"INSERT INTO {m.REPORTS} VALUES(%s,'intraday',%s,%s,%s,%s)",(now.date(),old,digest,body,old))
    def guard(c):
        assert c.execute('SELECT current_database()').fetchone()==('nova_ci',)
    m.guard=guard
    m.eligible=lambda phase,stamp:phase=='intraday'
    assert not m.claim_repeat(dsn,'intraday',datetime.now(KST),3)
    assert m.claim_repeat(dsn,'intraday',datetime.now(KST),2)
    assert not m.claim_repeat(dsn,'intraday',datetime.now(KST),2)
    assert not m.claim_repeat(dsn,'intraday',datetime.now(KST),3)
    bad=dict(depth=dict(state='HTTP_RATE_LIMITED'),trades=dict(state='SKIPPED_PRIOR_QUERY_FAILED'))
    h=m.save_repeat(dsn,'intraday',datetime.now(KST),bad,('test-only-token',),2)
    assert h
    assert not m.claim_repeat(dsn,'intraday',datetime.now(KST),3)
    with psycopg.connect(dsn) as c:
        assert c.execute(f"SELECT digest FROM {m.REPORTS} WHERE day=%s AND phase='intraday'",(now.date(),)).fetchone()==(digest,)
        assert c.execute(f"SELECT count(*) FROM {m.REPEAT_REPORTS} WHERE day=%s",(now.date(),)).fetchone()==(1,)
    print('Kiwoom immutable repeat claims and rate-limit stop verified')

if __name__=='__main__':main()
