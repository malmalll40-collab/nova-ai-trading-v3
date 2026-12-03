"""Historical-only bridge from verified NOVA daily KRX archive.

Read-only source and target preflight. No KRX calls, signal backfill, DDL,
privilege changes, or target writes. Exact Dec 2 recovery scope.
"""
import argparse
import hashlib
import json
import os

from forward_shadow.daily_archive import verify as verify_archive
from forward_shadow.collector import SERVICES, canonical as raw_canonical, parse_payload, convert
from research_v30.forward_krx_daily import MARKETS, normalize, index_row
from research_v30.volume_daily_stage import canonical, verify as verify_stage

DAY = "20261202"
ISO = "2026-12-02"
SOURCE_DIGEST = "8b17b0a8bfe4e97ce6b1775212a309ebfaa768809f6e16324d4fe52a01d05ab3"
EXPECTED_COUNTS = {"KOSPI": 935, "KOSDAQ": 1836}


def transform(body, digest, summary, count, *, expected_digest=SOURCE_DIGEST, expected_counts=None):
    expected_counts = EXPECTED_COUNTS if expected_counts is None else expected_counts
    if digest != expected_digest or summary.get("day") != DAY or summary.get("source") != "KRX_OFFICIAL":
        raise ValueError("source identity")
    if summary.get("complete") is not True or summary.get("market_counts") != expected_counts or count != sum(expected_counts.values()):
        raise ValueError("source coverage")
    responses = verify_archive(body, digest, DAY)
    payloads = {k: raw_canonical(v) for k, v in responses.items()}
    if summary.get("response_sha256") != {k: hashlib.sha256(v).hexdigest() for k,v in payloads.items()}:
        raise ValueError("response digest")
    _, manifest = convert(payloads, DAY, expected_counts)
    if manifest["sha256"] != summary.get("sha256") or manifest["market_counts"] != expected_counts:
        raise ValueError("archive readback")
    if manifest["index_close"] != summary.get("index_close"):
        raise ValueError("index readback")
    stocks, indices = [], []
    for service, (kind, market) in SERVICES.items():
        rows = parse_payload(payloads[service], DAY)
        if kind == "sto":
            normalized = normalize(rows, market, DAY)
            if len(normalized) != expected_counts[market]:
                raise ValueError("normalized market coverage")
            stocks.extend(normalized)
        else:
            indices.append(index_row(rows, market, DAY))
    stocks.sort(key=lambda x: (x["market"],x["ISU_CD"]))
    indices.sort(key=lambda x: x["market"])
    if len(stocks) != count or len({x["ISU_CD"] for x in stocks}) != count or {x["market"] for x in indices} != set(MARKETS) or len(indices) != 2:
        raise ValueError("stage shape")
    target_digest = hashlib.sha256(canonical({"stocks":stocks,"indices":indices}).encode()).hexdigest()
    return stocks, indices, target_digest


def connection(dsn, database, role):
    from psycopg import connect
    from psycopg.conninfo import conninfo_to_dict
    p = conninfo_to_dict(dsn)
    if p.get("dbname") != database or p.get("user") != role or not p.get("host","").endswith(".neon.tech") or "," in p.get("host","") or p.get("hostaddr") or p.get("sslmode") not in ("require","verify-ca","verify-full"):
        raise ValueError("dedicated TLS role")
    return connect(dsn, connect_timeout=10)


def preview(source_db, target_db):
    with source_db() as c:
        c.execute("SET TRANSACTION READ ONLY")
        c.execute("SET LOCAL statement_timeout='30s'")
        if c.execute("SELECT current_database(),current_user").fetchone() != ("neondb","nova_archive_bridge_reader"):
            raise ValueError("source role")
        row = c.execute("SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s",(DAY,)).fetchone()
        if not row:
            raise ValueError("missing source")
        stocks, indices, digest = transform(bytes(row[0]),row[1],row[2],row[3])
    with target_db() as c:
        c.execute("SET TRANSACTION READ ONLY")
        c.execute("SET LOCAL statement_timeout='30s'")
        if c.execute("SELECT current_database(),current_user").fetchone() != ("nova_research","nova_volume_collector"):
            raise ValueError("target role")
        attempts = c.execute("SELECT attempt_no,state FROM nova_volume_stage.window_attempt WHERE day=%s ORDER BY attempt_no",(ISO,)).fetchall()
        if attempts != [(1,"PUBLICATION_PENDING"),(2,"PUBLICATION_PENDING")]:
            raise ValueError("reviewed attempt evidence changed")
        old = c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(ISO,)).fetchone()
        draft = c.execute("SELECT 1 FROM nova_energy_pro_draft.daily_draft WHERE day=%s",(ISO,)).fetchone()
        if draft:
            raise ValueError("existing draft requires review")
        if old:
            if old[0] != digest:
                raise ValueError("existing snapshot conflict")
            verify_stage(c,ISO,digest)
    return dict(status="EXISTING_SNAPSHOT_READBACK_OK" if old else "VERIFIED_ARCHIVE_READY_FOR_SEPARATE_IMPORT",
                day=DAY,source_sha256=SOURCE_DIGEST,target_sha256=digest,stock_rows=len(stocks),
                index_rows=len(indices),historical_only=True,db_write=False,provider_calls=0,
                inventory_verified=False,prospective_receipt=False,orders_enabled=False)


def self_test():
    from forward_shadow.daily_archive import encode
    payloads = {}
    for i,(service,(kind,market)) in enumerate(SERVICES.items(),1):
        if kind=="sto":
            rows=[dict(BAS_DD=DAY,MKT_NM=market,ISU_CD=f"{i:06}",TDD_CLSPRC="100",
                       CMPPREVDD_PRC="0",TDD_OPNPRC="100",TDD_HGPRC="101",TDD_LWPRC="99",
                       ACC_TRDVOL="100",ACC_TRDVAL="10000",MKTCAP="100000",LIST_SHRS="1000")]
        else:
            rows=[dict(BAS_DD=DAY,IDX_NM=MARKETS[market][2],CLSPRC_IDX="1000.1")]
        payloads[service]=raw_canonical({"OutBlock_1":rows})
    counts={"KOSPI":1,"KOSDAQ":1}
    body,source=encode(payloads)
    _,summary=convert(payloads,DAY,counts)
    s,i,d=transform(body,source,summary,2,expected_digest=source,expected_counts=counts)
    assert len(s)==2 and len(i)==2 and len(d)==64
    for args in [(body,"0"*64,summary,2),(body,source,summary,3),(body,source,dict(summary,sha256="0"*64),2),
                 (body,source,dict(summary,response_sha256={}),2)]:
        try:
            transform(*args,expected_digest=source,expected_counts=counts)
        except ValueError:
            pass
        else:
            raise AssertionError("accepted mismatched archive")
    print("ARCHIVE_BRIDGE_SOURCE_HASH_COVERAGE_STAGE_DIGEST_OK")


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--preview",action="store_true")
    a=p.parse_args()
    if a.self_test:
        self_test()
    elif a.preview:
        print(json.dumps(preview(lambda: connection(os.environ["NOVA_ARCHIVE_BRIDGE_SOURCE_DSN"],"neondb","nova_archive_bridge_reader"),
                                 lambda: connection(os.environ["NOVA_VOLUME_RESEARCH_DSN"],"nova_research","nova_volume_collector")),allow_nan=False))
    else:
        p.error("explicit --self-test or --preview required")
