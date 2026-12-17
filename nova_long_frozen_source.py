"""Local verified prefix bridge for frozen long research; read-only only."""
from datetime import date, datetime
from pathlib import Path
import pandas as pd
import nova_adaptive_multifactor_v1 as v1
import nova_adaptive_multifactor_long as long
import nova_composite_discovery as cd
import nova_atr_reversal_research as atr
import nova_atr_down_index_source as idx
import nova_atr_forward_source as src
import nova_long_frozen_forward as f
from nova_atr_reviewed_calendar import reviewed_sessions

BASE="20261125"

def append_days(frames,index,days,panel,required,fetch,cutoff,unpack=src.unpack,base_counts=None):
    f.need(days==sorted(set(days)) and days[-1]==BASE,"BASE_CALENDAR")
    f.need(required==sorted(set(required)) and all(d>BASE and f.valid_day(d) for d in required),"APPEND_CALENDAR")
    f.need(cutoff.tzinfo is not None,"CUTOFF")
    prior=dict(src.d.BASE_COUNTS if base_counts is None else base_counts)
    parts={m:[frames[m]] for m in v1.MARKETS}
    out={m:dict(index[m]) for m in v1.MARKETS}
    proofs=[]
    for day in required:
        row=fetch(day)
        f.need(row is not None,"MISSING_ARCHIVE_DAY:"+day)
        f.need(row[0]==day and row[5] is not None and row[5].tzinfo is not None and row[5]<=cutoff,"LATE_OR_WRONG_ARCHIVE_DAY")
        stocks,prior,digest=unpack(row,day,prior,cutoff)
        f.need(set(stocks)==set(v1.MARKETS),"STOCK_MARKETS")
        closes=row[4].get("index_close")
        f.need(isinstance(closes,dict) and set(closes)==set(v1.MARKETS),"INDEX_CLOSES")
        for m in v1.MARKETS:
            q=stocks[m]
            f.need(q.day.eq(day).all() and not q.code.duplicated().any(),"STOCK_IDENTITY")
            q=q[q.code.isin(panel[m])]
            f.need(not q.empty,"EMPTY_PANEL_DAY")
            parts[m].append(q)
            out[m][day]=idx.positive(closes[m])
        proofs.append(dict(day=day,digest=digest,stored_at=row[5].isoformat()))
    return {m:pd.concat(parts[m],ignore_index=True) for m in v1.MARKETS},out,days+required,proofs

def read_prefix(root,recent,seed,dsn,decision,cutoff):
    """Caller supplies reviewed preopen cutoff; not independent provenance."""
    import psycopg
    from nova_atr_history_restore import begin_read_only_snapshot
    f.need(f.valid_day(decision) and decision>=f.FIRST and cutoff.tzinfo is not None,"DECISION_SCOPE")
    root,recent,seed=map(Path,(root,recent,seed))
    long.verify_inputs(root,recent,seed)
    days,frames=cd.load(root,recent)
    _,old_days,old_idx,_,digests=atr.annual(root)
    f.need(len(old_days)==1721 and old_days==days[:1721],"ANNUAL_CALENDAR")
    f.need(all(digests.get(f"NOVA_KRX_{y}.zip")==p for y,p in zip(range(2016,2024),cd.PINS)),"ANNUAL_DIGESTS")
    new_idx=idx.seed(seed.read_bytes(),days[1721:])
    index={m:{**old_idx[m],**new_idx[m]} for m in v1.MARKETS}
    panel={m:sorted(frames[m].code.unique()) for m in v1.MARKETS}
    provenance=dict(annual=digests,recent=cd.RECENT,index_seed=idx.SEED_SHA)
    return append_verified_prefix(frames,index,days,panel,provenance,dsn,decision,cutoff)

def append_verified_prefix(frames,index,days,panel,provenance,dsn,decision,cutoff):
    """Shared read-only append of fully verified dated KRX archive rows."""
    import psycopg
    from nova_atr_history_restore import begin_read_only_snapshot
    f.need(f.valid_day(decision) and decision>=f.FIRST and cutoff.tzinfo is not None,"DECISION_SCOPE")
    f.need(days==sorted(set(days)) and len(days)==2450 and days[0]=="20161128" and days[-1]==BASE,"BASE_CALENDAR")
    f.need(set(frames)==set(index)==set(v1.MARKETS) and all(set(index[m])==set(days) for m in v1.MARKETS),"BASE_SCOPE")
    f.need(set(provenance) in ({"annual","recent","index_seed"},{"compact_seed_sha256","manifest_sha256"}),"BASE_PROVENANCE")
    manifest,_=f.manifest()
    f.need(f.panel_digest(panel)==manifest["fixed_panel_sha256"],"PANEL_HASH")
    sessions=reviewed_sessions(date.fromisoformat(BASE),date.fromisoformat(decision))
    required=[d.strftime("%Y%m%d") for d in sessions if d>date.fromisoformat(BASE)]
    f.need(bool(required) and required[-1]==decision and len(required)<=120,"REVIEWED_CALENDAR")
    with psycopg.connect(dsn,connect_timeout=8) as db:
        begin_read_only_snapshot(db)
        db.execute("SET LOCAL statement_timeout='20s'")
        f.need(db.execute("SELECT current_database(),current_user").fetchone()==("neondb","nova_atr_source_reader"),"SOURCE_IDENTITY")
        f.need(db.execute("SELECT has_table_privilege(current_user,'nova_krx_daily_v1.daily','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()==(False,),"SOURCE_WRITE_PRIVILEGE")
        now=db.execute("SELECT clock_timestamp()").fetchone()[0]
        f.need(cutoff<=now,"FUTURE_CUTOFF")
        def fetch(day):
            return db.execute("SELECT day,body,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily WHERE day=%s",(day,)).fetchone()
        frames,index,days,proofs=append_days(frames,index,days,panel,required,fetch,cutoff)
    for frame in frames.values():
        for k in ("open","high","low","close","vol","delta","shares","cap"):
            frame[k]=pd.to_numeric(frame[k].astype(str).str.replace(",","",regex=False),errors="coerce")
    source_sha=v1.digest(dict(**provenance,
        fixed_panel=manifest["fixed_panel_sha256"],days=days,append=proofs))
    return frames,index,days,panel,source_sha
