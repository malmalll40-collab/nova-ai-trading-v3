"""Disposable local PostgreSQL test: actual append, rollback, readback, replay."""
import psycopg
from psycopg.types.json import Jsonb
from research_energy_pro.archive_stage_bridge import append
from research_v30.volume_daily_stage import canonical
import hashlib
ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_ci"
DB="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
WRITER="postgresql://nova_volume_collector:local_ci_only@127.0.0.1:5432/nova_research"
def main():
    with psycopg.connect(ADMIN,autocommit=True) as c:
        c.execute("CREATE DATABASE nova_research")
        c.execute("CREATE ROLE nova_volume_stage_writer NOLOGIN")
        c.execute("CREATE ROLE nova_volume_collector LOGIN PASSWORD 'local_ci_only'")
        c.execute("GRANT nova_volume_stage_writer TO nova_volume_collector WITH SET TRUE, INHERIT FALSE")
    with psycopg.connect(DB) as c:
        c.execute("CREATE SCHEMA nova_volume_stage")
        c.execute("CREATE TABLE nova_volume_stage.collection_attempt(day date PRIMARY KEY)")
        c.execute("CREATE TABLE nova_volume_stage.snapshot(day date PRIMARY KEY,digest text,inventory_verified boolean NOT NULL DEFAULT false)")
        c.execute("CREATE TABLE nova_volume_stage.stock(day date REFERENCES nova_volume_stage.snapshot(day),code text,market text,payload jsonb,PRIMARY KEY(day,code))")
        c.execute("CREATE TABLE nova_volume_stage.market_index(day date REFERENCES nova_volume_stage.snapshot(day),market text,payload jsonb,PRIMARY KEY(day,market))")
        c.execute("GRANT USAGE ON SCHEMA nova_volume_stage TO nova_volume_stage_writer")
        c.execute("GRANT SELECT ON ALL TABLES IN SCHEMA nova_volume_stage TO nova_volume_stage_writer")
        for table,columns in [('collection_attempt','day'),('snapshot','day,digest'),('stock','day,code,market,payload'),('market_index','day,market,payload')]:
            c.execute(f"GRANT INSERT({columns}) ON nova_volume_stage.{table} TO nova_volume_stage_writer")
    def prepared(day):
        stocks=[dict(BAS_DD=day,market=m,ISU_CD=code) for m,code in [('KOSDAQ','000002'),('KOSPI','000001')]]
        indices=[dict(day=day,market=m,close='100') for m in ['KOSDAQ','KOSPI']]
        digest=hashlib.sha256(canonical(dict(stocks=stocks,indices=indices)).encode()).hexdigest()
        return stocks,indices,digest
    factory=lambda:psycopg.connect(WRITER)
    a=prepared('20261204')
    assert append(factory,'20261204',a,Jsonb)['state']=='ARCHIVE_STAGE_READBACK_OK'
    assert append(factory,'20261204',a,Jsonb)['state']=='EXISTING_READBACK_OK'
    try:append(factory,'20261204',(a[0],a[1],'0'*64),Jsonb)
    except ValueError as e:assert str(e)=='IMMUTABLE_CONFLICT'
    else:raise AssertionError('conflict accepted')
    b=prepared('20261207')
    try:append(factory,'20261207',(b[0],b[1],'0'*64),Jsonb)
    except ValueError:pass
    else:raise AssertionError('bad readback accepted')
    with psycopg.connect(DB) as c:
        assert c.execute("SELECT count(*) FROM nova_volume_stage.collection_attempt WHERE day='2026-12-07'").fetchone()==(0,)
        assert c.execute("SELECT count(*) FROM nova_volume_stage.snapshot WHERE day='2026-12-07'").fetchone()==(0,)
        c.execute("INSERT INTO nova_volume_stage.collection_attempt(day) VALUES ('2026-12-07')")
    try:append(factory,'20261207',b,Jsonb)
    except ValueError as e:assert str(e)=='PREEXISTING_CLAIM'
    else:raise AssertionError('existing claim ignored')
    print('Archive stage bridge PostgreSQL PASS: append, readback, idempotence, immutable conflict, rollback, claim guard')
if __name__=='__main__':main()
