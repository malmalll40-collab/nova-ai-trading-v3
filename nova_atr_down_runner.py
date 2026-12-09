"""Explicit down ATR operator entry point; disabled by default, no scheduler or DDL."""
import argparse,json,os
from pathlib import Path
import nova_atr_down_observe as observe
import nova_atr_down_store as store
import nova_atr_down_outcomes as outcomes
import nova_atr_down_index_source as ix
import nova_atr_history_restore as hist
from nova_atr_connection_preflight import archive_scope
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_atr_forward_source import FIRST,BASE
from krx_publication import local

def preflight(source_dsn,writer_dsn):
    import psycopg
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='20s'")
        manifest=hist.checked_manifest(db)
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        sessions=list(reviewed_sessions(FIRST,now.date()))
        days=[v.strftime("%Y%m%d") for v in sessions if v<=BASE]
        index=ix.read_seed(db,days)
        meta=db.execute("SELECT name,rows,raw_sha,octet_length(body) FROM nova_energy_pro_archive_read.chunk").fetchall()
        expected={x["file"]:(x["rows"],x["raw_sha256"],x["compressed_bytes"]) for x in manifest["chunks"]}
        if len(meta)!=len(expected) or {n:(r,h,b) for n,r,h,b in meta}!=expected:
            raise ValueError("CHUNK_METADATA")
        rows=db.execute("SELECT day,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily ORDER BY day LIMIT 151").fetchall()
        if len(rows)>150:
            raise ValueError("PILOT_CAP")
        scope=archive_scope(now,sessions,rows)
        for day,h,n,m,t in rows:
            closes=m.get("index_close") if isinstance(m,dict) else None
            try:
                if not isinstance(closes,dict) or set(closes)!=set(ix.MARKETS):
                    raise ValueError("INDEX_CLOSES")
                for v in closes.values():ix.positive(v)
            except (ValueError,TypeError,OverflowError):
                if day not in scope["invalid_days"]:scope["invalid_days"].append(day)
                scope["source_metadata_ready"]=False
    with psycopg.connect(writer_dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='10s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_atr_writer"):
            raise ValueError("WRITER_IDENTITY")
        privileges=db.execute("""SELECT has_table_privilege(current_user,%s,'SELECT'),
          has_table_privilege(current_user,%s,'UPDATE,DELETE,TRUNCATE'),
          has_schema_privilege(current_user,'nova_atr_down_v1','CREATE'),
          has_column_privilege(current_user,%s,'stored_at','INSERT'),
          has_column_privilege(current_user,%s,'entry_day','INSERT'),
          has_column_privilege(current_user,%s,'prepared_at','INSERT'),
          has_column_privilege(current_user,%s,'entry_open','INSERT'),
          has_column_privilege(current_user,%s,'digest','INSERT'),
          has_column_privilege(current_user,%s,'packed','INSERT')""",(store.TABLE,)*8).fetchone()
        if privileges!=(True,False,False,False,True,True,True,True,True):
            raise ValueError("WRITER_PRIVILEGES")
        n=db.execute(f"SELECT count(*) FROM {store.TABLE}").fetchone()[0]
        size=db.execute("SELECT pg_database_size(current_database())").fetchone()[0]
        if n>=120 or size+2097152+16777216>367001600:
            raise ValueError("STORE_CAP")
        writer_now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        if abs((writer_now-now).total_seconds())>60:
            raise ValueError("CLOCK_SCOPE")
    return dict(state="DOWN_ATR_PREFLIGHT_METADATA_ONLY",source=scope,chunk_count=len(meta),
                index_sessions={m:len(v) for m,v in index.items()},writer_batch_count=n,
                writer_database_bytes=size,activation_authorized=False,archive_bytes_verified_this_run=False,
                db_write=False,provider_calls=0,signal_authorized=False,orders_enabled=False,
                independent_observation_verified=False)

def run(mode,root=None,*,apply=False,cache_dir=None,env=None):
    env=os.environ if env is None else env
    if mode not in ("preflight","preview","observe","outcomes","prewarm") or (apply!=(mode=="observe")) or (root is not None and cache_dir is not None):
        raise ValueError("MODE")
    if (root is not None or cache_dir is not None) and mode not in ("preview","observe","prewarm"):
        raise ValueError("HISTORY_MODE")
    if mode!="preflight" and env.get("NOVA_ATR_DOWN_FORWARD_ENABLED")!="1":
        return dict(state="DISABLED",provider_calls=0,db_write=False,orders_enabled=False,signal_authorized=False)
    source=env.get("NOVA_ATR_SOURCE_READ_DSN","").strip()
    writer=env.get("NOVA_ATR_WRITER_DSN","").strip()
    if not source or (mode in ("preflight","observe","outcomes") and not writer):
        raise ValueError("CONFIGURATION")
    if mode=="preflight":return preflight(source,writer)
    if mode=="outcomes":return outcomes.run(source,writer)
    if mode=="prewarm":
        if root is not None or cache_dir is None:raise ValueError("CACHE_DIR_REQUIRED")
        from nova_atr_history_cache import prewarm
        return prewarm(source,cache_dir)
    if mode=="observe":
        check=preflight(source,writer)
        if not check["source"]["source_metadata_ready"] or not check["source"]["first_anchor_reached"]:
            raise ValueError("SOURCE_NOT_READY")
    q=observe.prepare(source,root,cache_dir=cache_dir)
    if apply:return store.persist(writer,q)
    return dict(state="DOWN_ATR_PREVIEW_ONLY",asof=q["asof"],
                candidate_count=sum(len(r["rows"]) for r in q["reports"].values()),
                eligible_history_count=sum(r["eligible_history_count"] for r in q["reports"].values()),
                provider_calls=0,db_write=False,orders_enabled=False,signal_authorized=False,
                independent_observation_verified=False)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("preflight","preview","observe","outcomes","prewarm"))
    p.add_argument("--root",type=Path)
    p.add_argument("--cache-dir",type=Path)
    p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    try:print(json.dumps(run(a.mode,a.root,apply=a.apply,cache_dir=a.cache_dir),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(state="DOWN_ATR_RESEARCH_BLOCKED",error_type=type(exc).__name__,orders_enabled=False,signal_authorized=False)))
        raise SystemExit(1) from None
