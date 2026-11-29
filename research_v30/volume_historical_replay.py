"""Read-only historical replay bridge, fixed 2026-11-27 cutoff.
Never writes a signal/receipt, changes a strategy, or uses future data.
Historical indices must be supplied privately; observed dates are not an
independently certified exchange calendar. Not a prospective test.
"""
import argparse
import io
import json
import os
from datetime import datetime
from decimal import Decimal
import pandas as pd
from research_v30.forward_krx_daily import FIELDS, NUM, integer
from research_v30.volume_daily_stage import verify
from research_v30.volume_source_continuity import REVIEWED_CLOSES
from research_v30.volume_forward_dry_run import dry_run

ARCHIVE_END = "20261125"
CUTOFF = "20261127"
EXTRA = ["20261126", CUTOFF]
MARKETS = {"KOSPI", "KOSDAQ"}

def stock_frame(rows):
    df = pd.DataFrame(rows, columns=FIELDS)
    for k in NUM:
        df[k] = df[k].map(integer)
        if k != "CMPPREVDD_PRC" and df[k].lt(0).any():
            raise ValueError("negative unsigned stock field")
    return df

def assemble(archive, stage, history_index, stage_index):
    if list(archive.columns) != list(FIELDS) or list(stage.columns) != list(FIELDS):
        raise ValueError("stock schema")
    if archive.empty or archive.BAS_DD.max() != ARCHIVE_END or sorted(stage.BAS_DD.unique()) != EXTRA:
        raise ValueError("archive or staged date mismatch")
    raw = pd.concat([archive, stage], ignore_index=True)
    days = sorted(raw.BAS_DD.unique())
    if any(datetime.strptime(d, "%Y%m%d").strftime("%Y%m%d") != d or d > CUTOFF for d in days):
        raise ValueError("invalid or future date")
    if raw.duplicated(["BAS_DD", "ISU_CD"]).any() or not raw.groupby("BAS_DD").market.agg(lambda x: set(x)==MARKETS).all():
        raise ValueError("duplicate or missing stock market")
    if not raw.ISU_CD.str.fullmatch(r"[0-9A-Z]{6}").all():
        raise ValueError("stock code")
    sources = []
    for frame in (history_index, stage_index):
        if set(frame.columns) != {"day", "market", "close"} or frame.columns.duplicated().any():
            raise ValueError("index schema")
        values = {}
        for r in frame.to_dict("records"):
            d, m = r["day"], r["market"]
            if d not in days or m not in MARKETS or (d,m) in values:
                raise ValueError("index date, duplicate, or market mismatch")
            v = Decimal(str(r["close"]))
            if not v.is_finite() or v <= 0:
                raise ValueError("invalid index close")
            values[d,m] = v
        sources.append(values)
    hist, api = sources
    if set(api) != {(d,m) for d in EXTRA for m in MARKETS}:
        raise ValueError("staged index coverage")
    for (d,m),v in api.items():
        if (d,m) in hist and hist[d,m] != v:
            iso = datetime.strptime(d,"%Y%m%d").date().isoformat()
            if REVIEWED_CLOSES.get((iso,m)) != (hist[d,m],v):
                raise ValueError("unresolved index conflict")
    combined = {**hist, **api}
    if set(combined) != {(d,m) for d in days for m in MARKETS}:
        raise ValueError("missing historical index")
    indices = pd.DataFrame([dict(day=d,market=m,close=float(v)) for (d,m),v in combined.items()])
    return raw, indices, days

def load_archive(dsn):
    from research_krx_archive import tx, load, metadata, chunk, MANIFEST_SHA, NS, NCHUNKS, TOTAL
    frames = []
    with tx(dsn) as cur:
        cur.execute("SELECT current_database()")
        if cur.fetchone() != ("neondb",):
            raise ValueError("wrong archive database")
        manifest, coverage = load(cur)
        from research_krx_archive import sha
        if coverage is None or sha(bytes(coverage)) != manifest["coverage_sha256"]:
            raise ValueError("coverage digest")
        if len(metadata(cur, manifest)) != NCHUNKS:
            raise ValueError("archive incomplete")
        for item in manifest["chunks"]:
            cur.execute(f"SELECT body FROM {NS}.chunk WHERE id=%s AND name=%s",(MANIFEST_SHA,item["file"]))
            body = chunk(bytes(cur.fetchone()[0]),item)
            df = pd.read_csv(io.BytesIO(body),dtype=str,keep_default_na=False,usecols=list(FIELDS))
            frames.append(stock_frame(df[list(FIELDS)]))
    raw = pd.concat(frames,ignore_index=True)
    if len(raw) != TOTAL:
        raise ValueError("archive row count")
    return raw

def load_stage(dsn):
    import psycopg
    stocks, indices = [], []
    with psycopg.connect(dsn,connect_timeout=10) as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        c.execute("SET LOCAL statement_timeout='60s'")
        if c.execute("SELECT current_database(),current_user").fetchone() != ("nova_research","nova_volume_collector"):
            raise ValueError("wrong staging identity")
        for d in EXTRA:
            iso = datetime.strptime(d,"%Y%m%d").date().isoformat()
            verify(c,iso)
            stocks.extend(r[0] for r in c.execute("SELECT payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code",(iso,)).fetchall())
            indices.extend(r[0] for r in c.execute("SELECT payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market",(iso,)).fetchall())
    return stock_frame(stocks),pd.DataFrame(indices)

def self_test():
    def stocks(days):
        return stock_frame([dict(market=m,BAS_DD=d,ISU_CD=c,**{k:100 for k in NUM})
                            for d in days for m,c in (("KOSPI","000001"),("KOSDAQ","000002"))])
    def ix(days):
        return pd.DataFrame([dict(day=d,market=m,close="100") for d in days for m in sorted(MARKETS)])
    a,s,h,i = stocks([ARCHIVE_END]),stocks(EXTRA),ix([ARCHIVE_END]),ix(EXTRA)
    raw,indices,days=assemble(a,s,h,i)
    assert len(raw)==6 and len(indices)==6 and days[-1]==CUTOFF
    cases=[(a,s,h.iloc[:1],i),(a,stocks(EXTRA+["20261130"]),h,i),
           (pd.concat([a,a]),s,h,i),(a,s,pd.concat([h,ix(["20261130"])]),i),
           (a,s,pd.concat([h,ix(EXTRA).assign(close="101")]),i)]
    for args in cases:
        try: assemble(*args)
        except ValueError: pass
        else: raise AssertionError("invalid input accepted")
    print("Historical replay cutoff, completeness, duplicate and conflict tests passed.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--historical-index-csv")
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    if args.self_test:
        self_test();return
    if not args.historical_index_csv:
        p.error("private historical index CSV required: day,market,close")
    try:
        a=load_archive(os.environ["NOVA_ARCHIVE_READ_DSN"])
        s,i=load_stage(os.environ["NOVA_VOLUME_RESEARCH_DSN"])
        h=pd.read_csv(args.historical_index_csv,dtype=str,keep_default_na=False)
        raw,indices,days=assemble(a,s,h,i)
        result=dry_run(raw,indices,days,CUTOFF)
        result.update(source_rows=len(raw),observed_sessions=len(days),
                      calendar_verified=False,inventory_verified=False,
                      prospective_activation=False,training_ready=False)
        print(json.dumps(result))
    except Exception as exc:
        print(json.dumps(dict(status="BLOCKED",error_type=type(exc).__name__,orders_enabled=False)))
        raise SystemExit(1) from None

if __name__=="__main__":
    main()
