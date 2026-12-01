"""Isolated PostgreSQL integration of nonempty draft recording and outcome adapter.
Only disposable localhost fixtures; never connects to Neon or produces formal evidence.
"""
from datetime import date, datetime, timedelta
import hashlib
import json
from unittest.mock import patch
import psycopg
from psycopg.types.json import Jsonb
from research_energy_pro import cloud_runner as cloud
from research_energy_pro import contextual_comparison as context
from research_energy_pro import manual_neon_outcome as manual
from research_energy_pro.selector import canonical,draft_receipt

ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
ROLE="postgresql://nova_volume_collector:local_test_only@127.0.0.1:5432/nova_research"
DAY="20261201"
NO_SIGNAL="20261202"
AS_OF="20261208"

class TestClock(datetime):
    @classmethod
    def now(cls,tz=None):
        return datetime(2026,12,9,12,tzinfo=cloud.KST).astimezone(tz) if tz else datetime(2026,12,9,12)

def connect(dsn,db):
    assert dsn=="local-fixture" and db=="nova_research"
    return psycopg.connect(ROLE)

def must_fail(fn):
    try:fn()
    except (ValueError,psycopg.Error):return
    raise AssertionError("unexpected acceptance")

def seed_fixture():
    days=[];d=date(2026,11,25)
    while len(days)<729:
        if d.weekday()<5:days.append(d.strftime("%Y%m%d"))
        d-=timedelta(days=1)
    days.sort()
    body=("day,market,close\n"+"".join(f"{d},{m},{1000+i}\n" for i,d in enumerate(days) for m in ("KOSPI","KOSDAQ"))).encode()
    cal=days+list(cloud.HIST)
    return body,hashlib.sha256(json.dumps(cal,indent=2).encode()).hexdigest()

def stage(c,day):
    px=100 if day<=DAY else 105
    prev=100 if day<=NO_SIGNAL else 105
    stocks=[]
    for code,market in (("000001","KOSPI"),("000002","KOSDAQ")):
        stocks.append(dict(market=market,BAS_DD=day,ISU_CD=code,TDD_CLSPRC=px,
            CMPPREVDD_PRC=px-prev,TDD_OPNPRC=100 if day==NO_SIGNAL else px,
            TDD_HGPRC=110,TDD_LWPRC=99,ACC_TRDVOL=100,ACC_TRDVAL=100*px,MKTCAP=1000*px,LIST_SHRS=1000))
    indices=[dict(day=day,market=m,close="1900") for m in ("KOSDAQ","KOSPI")]
    stocks.sort(key=lambda r:(r["market"],r["ISU_CD"]))
    digest=cloud.sha(canonical(dict(stocks=stocks,indices=indices)).encode())
    iso=date.fromisoformat(day).isoformat()
    c.execute("INSERT INTO nova_volume_stage.snapshot(day,digest) VALUES(%s,%s)",(iso,digest))
    for r in stocks:c.execute("INSERT INTO nova_volume_stage.stock VALUES(%s,%s,%s,%s)",(iso,r["ISU_CD"],r["market"],Jsonb(r)))
    for r in indices:c.execute("INSERT INTO nova_volume_stage.market_index VALUES(%s,%s,%s)",(iso,r["market"],Jsonb(r)))
    return digest

def feature(day,code="000001"):
    return dict(day=day,code=code,core=True,turnover_log=10.,atr_pct=.03,compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.2)

def main():
    seed,cal=seed_fixture()
    with psycopg.connect(ADMIN) as c:
        c.execute("CREATE ROLE nova_volume_collector LOGIN PASSWORD 'local_test_only'")
        c.execute("CREATE SCHEMA nova_volume_stage")
        c.execute("CREATE SCHEMA nova_energy_pro_draft")
        c.execute("CREATE TABLE nova_volume_stage.snapshot(day date PRIMARY KEY,digest text NOT NULL,received_at timestamptz NOT NULL DEFAULT now(),inventory_verified boolean NOT NULL DEFAULT false)")
        c.execute("CREATE TABLE nova_volume_stage.stock(day date REFERENCES nova_volume_stage.snapshot(day),code text,market text,payload jsonb,PRIMARY KEY(day,code))")
        c.execute("CREATE TABLE nova_volume_stage.market_index(day date REFERENCES nova_volume_stage.snapshot(day),market text,payload jsonb,PRIMARY KEY(day,market))")
        c.execute("CREATE TABLE nova_energy_pro_draft.private_seed(id text PRIMARY KEY,body bytea NOT NULL)")
        c.execute("CREATE TABLE nova_energy_pro_draft.daily_draft(day date PRIMARY KEY,payload text NOT NULL,sha256 text NOT NULL,received_at timestamptz NOT NULL DEFAULT clock_timestamp())")
        c.execute("GRANT USAGE ON SCHEMA nova_volume_stage,nova_energy_pro_draft TO nova_volume_collector")
        c.execute("GRANT SELECT ON ALL TABLES IN SCHEMA nova_volume_stage,nova_energy_pro_draft TO nova_volume_collector")
        c.execute("GRANT INSERT(day,payload,sha256) ON nova_energy_pro_draft.daily_draft TO nova_volume_collector")
        c.execute("INSERT INTO nova_energy_pro_draft.private_seed VALUES('index_20261125',%s)",(seed,))
        hist={d:stage(c,d) for d in cloud.HIST}
        for d in cloud.EXPECTED[:cloud.EXPECTED.index(AS_OF)+1]:stage(c,d)
    # Original frozen functions are exercised; only isolated test connection,
    # synthetic seed/history hashes and clock are substituted.
    with patch.object(cloud,"conn",connect),patch.object(context,"conn",connect),patch.object(manual,"conn",connect),patch.object(cloud,"SEED",cloud.sha(seed)),patch.object(cloud,"CAL",cal),patch.object(cloud,"HIST",hist),patch.object(context,"datetime",TestClock),patch.object(manual,"datetime",TestClock):
        cloud.check_files()
        assert context.run_context("local-fixture",AS_OF)["status"]=="NO_DRAFTS"
        d=draft_receipt(DAY,[feature(DAY)],"a"*64)
        e=draft_receipt(NO_SIGNAL,[],"b"*64)
        with patch.object(cloud,"target",return_value=None):
            must_fail(lambda:cloud.append("local-fixture",DAY,d))
        with patch.object(cloud,"target",return_value=DAY):
            cloud.append("local-fixture",DAY,d)
            cloud.append("local-fixture",DAY,d)
            must_fail(lambda:cloud.append("local-fixture",DAY,draft_receipt(DAY,[],"c"*64)))
        with patch.object(cloud,"target",return_value=NO_SIGNAL):cloud.append("local-fixture",NO_SIGNAL,e)
        with psycopg.connect(ROLE) as c:
            assert c.execute("SELECT count(*) FROM nova_energy_pro_draft.daily_draft").fetchone()==(2,)
        with psycopg.connect(ROLE) as c:
            must_fail(lambda:c.execute("UPDATE nova_energy_pro_draft.daily_draft SET payload='tampered'"))
            c.rollback()
        result=context.run_context("local-fixture",AS_OF)
        assert result["recorded_sessions"]==2 and len(result["missing_draft_sessions"])==4
        p=result["strategies"]["5d_60bps"]["pro"]
        assert p["mature"]==1 and p["known"]==1 and p["clean"]==1
        assert result["strategies"]["10d_60bps"]["pro"]["pending"]==1
        assert result["matched_five_core"]["5d_60bps"]["five_core_matched"]["known"]==1
        assert result["readiness_audit"]["formal_receipts_counted"]==0 and not result["formal_validation_ready"]
        assert result["strategy_adoption"]=="HOLD" and not result["orders_enabled"]
        plain=manual.run("local-fixture",AS_OF)
        assert plain["draft_count"]==2 and plain["results"][0]["strategies"]["pro"][0]["state"]=="KNOWN"
        assert plain["results"][1]["strategies"]["pro"]==[]
        with psycopg.connect(ADMIN) as c:
            c.execute("UPDATE nova_volume_stage.snapshot SET digest=%s WHERE day=%s",("0"*64,date.fromisoformat(AS_OF).isoformat()))
        must_fail(lambda:context.run_context("local-fixture",AS_OF))
        must_fail(lambda:manual.run("local-fixture",AS_OF))
    print("FORWARD_DB_INTEGRATION_OK; synthetic local PostgreSQL only; zero formal receipts")

if __name__=="__main__":main()
