"""Read-only authenticated evolution preflight; no credentials or raw rows returned."""
from datetime import date
import nova_atr_history_restore as h
from nova_atr_forward_source import BASE,FIRST
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_atr_down_index_source import read_seed
from nova_evolution_forward_contract import ANCHOR,POLICY,valid_hash
from nova_evolution_forward_store import TABLE
from krx_publication import local,latest_published
from krx_calendar_verified import get_krx_calendar

def scope(now,sessions,rows):
    now=local(now);pub=latest_published(now,sessions)
    expected=[x.strftime("%Y%m%d") for x in sessions if BASE<x and pub is not None and x<=pub]
    found=[r[0] for r in rows]
    if len(found)!=len(set(found)):raise ValueError("DUPLICATE_DAY")
    invalid=[]
    for day,digest,n,meta,stored in rows:
        if not valid_hash(digest) or type(n) is not int or n<=0 or not isinstance(meta,dict) or meta.get("day")!=day or meta.get("source")!="KRX_OFFICIAL" or meta.get("complete") is not True or set(meta.get("market_counts",{}))!={"KOSPI","KOSDAQ"} or sum(meta["market_counts"].values())!=n or stored is None or local(stored)>now:invalid.append(day)
    missing=sorted(set(expected)-set(found));unexpected=sorted(set(found)-set(expected))
    anchor=ANCHOR in sessions and now.date() in sessions and now.date()>=ANCHOR and (sessions.index(now.date())-sessions.index(ANCHOR))%POLICY["step_sessions"]==0
    preopen=False
    if anchor:
        opening=local(get_krx_calendar(now.date()).session_open(now.date().isoformat()).to_pydatetime())
        preopen=now<opening and pub==sessions[sessions.index(now.date())-1]
    return dict(latest_published=pub.isoformat() if pub else None,latest_stored=max(found,default=None),missing_days=missing,unexpected_days=unexpected,invalid_days=invalid,source_metadata_ready=bool(expected) and not(missing or unexpected or invalid),anchor_session=bool(anchor),observation_window_ready=bool(anchor and preopen),first_anchor_reached=now.date()>=ANCHOR)

def run(source_dsn,writer_dsn):
    import psycopg
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        h.begin_read_only_snapshot(db)
        db.execute("SET LOCAL statement_timeout='15s'")
        manifest=h.checked_manifest(db)
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        ds=list(reviewed_sessions(FIRST,now.date()))
        rows=db.execute("SELECT day,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily ORDER BY day LIMIT 151").fetchall()
        if len(rows)>150:raise ValueError("SOURCE_CAP")
        status=scope(now,ds,rows)
        meta=db.execute("SELECT name,rows,raw_sha,octet_length(body) FROM nova_energy_pro_archive_read.chunk").fetchall()
        expected={x["file"]:(x["rows"],x["raw_sha256"],x["compressed_bytes"]) for x in manifest["chunks"]}
        if len(meta)!=len(expected) or {n:(r,d,b) for n,r,d,b in meta}!=expected:raise ValueError("CHUNK_METADATA")
        read_seed(db,[d.strftime("%Y%m%d") for d in ds if d<=BASE])
    with psycopg.connect(writer_dsn,connect_timeout=5) as db:
        h.begin_read_only_snapshot(db)
        db.execute("SET LOCAL statement_timeout='10s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_evolution_writer"):raise ValueError("WRITER_IDENTITY")
        role=db.execute("SELECT rolcanlogin,rolinherit,rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls,(SELECT count(*) FROM pg_auth_members WHERE member=r.oid) FROM pg_roles r WHERE rolname=current_user").fetchone()
        if role!=(True,False,False,False,False,False,False,0):raise ValueError("WRITER_ROLE")
        privileges=db.execute("""SELECT has_table_privilege(current_user,%s,'SELECT'),
            has_table_privilege(current_user,%s,'UPDATE,DELETE,TRUNCATE'),
            has_schema_privilege(current_user,'nova_evolution_forward_v1','CREATE'),
            has_column_privilege(current_user,%s,'stored_at','INSERT'),
            has_column_privilege(current_user,%s,'entry_day','INSERT'),
            has_column_privilege(current_user,%s,'prepared_at','INSERT'),
            has_column_privilege(current_user,%s,'entry_open','INSERT'),
            has_column_privilege(current_user,%s,'digest','INSERT'),
            has_column_privilege(current_user,%s,'packed','INSERT')""",(TABLE,)*8).fetchone()
        if privileges!=(True,False,False,False,True,True,True,True,True):raise ValueError("WRITER_PRIVILEGES")
        cross=db.execute("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE c.relkind IN ('r','p','v','m') AND n.nspname NOT IN ('pg_catalog','information_schema','nova_evolution_forward_v1') AND n.nspname NOT LIKE 'pg_toast%%'
            AND (has_table_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE') OR has_any_column_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE'))""").fetchone()
        if cross!=(0,):raise ValueError("CROSS_LANE_PRIVILEGE")
        n=db.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]
        exists=db.execute(f"SELECT 1 FROM {TABLE} WHERE entry_day=%s",(now.date(),)).fetchone() is not None
        size=db.execute("SELECT pg_database_size(current_database())").fetchone()[0]
        writer_now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        if writer_now.date()!=now.date() or abs((writer_now-now).total_seconds())>60:raise ValueError("CLOCK_SCOPE")
    return dict(state="EVOLUTION_CONNECTION_PREFLIGHT_METADATA_ONLY",source=status,writer_batch_count=n,writer_entry_day_exists=exists,writer_database_bytes=size,writer_capacity_ready=n<60 and size+2097152+16777216<=367001600,chunk_count=len(meta),verified_member_count=len(manifest["members"]),archive_bytes_verified_this_run=False,activation_authorized=False,independent_observation_verified=False,signal_authorized=False,orders_enabled=False,provider_calls=0)
