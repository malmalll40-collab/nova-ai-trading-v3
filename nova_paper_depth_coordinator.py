"""Internal coordinator for one research-only paper entry round.

Prepare from the actual read-only parent and KRX archive metadata before open.
Submit only a complete normalized book cohort supplied by an independently
verified internal feed adapter. No such adapter is activated here. No broker
requests, polling, scheduler, HTTP route, retries, or manual-account mutation.
"""
from datetime import datetime,time
from krx_publication import local,KST
from nova_paper_cloud_ledger import require,SYMBOL
from nova_atr_forward_source import FIRST
from nova_atr_reviewed_calendar import reviewed_sessions
from krx_calendar_verified import get_krx_calendar
from nova_atr_connection_preflight import archive_scope
import nova_evolution_forward_contract as f
import nova_paper_evolution_bridge as bridge
import nova_paper_depth_receipt as receipt
import nova_paper_depth_store as store
import nova_paper_depth_preflight as preflight

def result(state,**extra):
    return dict(state=state,virtual_only=True,orders_enabled=False,
                execution_authorized=False,actual_feed_verified=False,
                independent_performance_verified=False,account_mutation=False,
                provider_calls=0,**extra)

def make_plan(rows,sessions,now,opening,source_days,source_times):
    now=local(now);opening=local(opening)
    if now.date()<f.ANCHOR:return result("BEFORE_FIRST_ENTRY")
    ds=f.days_checked(sessions)
    if now.date() not in ds:return result("NON_SESSION")
    j=ds.index(now.date());origin=ds.index(f.ANCHOR)
    if (j-origin)%f.POLICY["step_sessions"]:return result("NON_ENTRY_SESSION")
    if opening.date()!=now.date() or not time(8,35)<=now.time() or now>=opening:
        return result("OUTSIDE_PREOPEN_WINDOW")
    v=bridge.build(rows,ds,now,source_days,source_times)
    if not v["rounds"] or rows[-1][0]!=now.date():return result("WAITING_PARENT_OBSERVATION")
    expected=origin
    for row in rows:
        if ds.index(row[0])!=expected:return result("MISSING_PRIOR_ROUND")
        expected+=f.POLICY["step_sessions"]
    rd=v["rounds"][-1]
    if rd["cohort_complete"] is not True:return result("INCOMPLETE_COHORT")
    require(local(rows[-1][2])==opening,"OPEN_SCOPE")
    symbols=sorted({c["code"]+(".KS" if c["market"]=="KOSPI" else ".KQ")
                    for arm in f.POLICY["arms"] for c in rd["arms"][arm]["candidates"]})
    require(len(symbols)<=15 and all(SYMBOL.fullmatch(s) for s in symbols),"SYMBOLS")
    return result("PLAN_READY",entry_day=now.date().isoformat(),
                  opening=opening.isoformat(),prepared_at=now.isoformat(),
                  parent_digest=rows[-1][3],symbols=symbols,
                  policy_sha256=receipt.POLICY_SHA,db_write=False)

def load_plan(source_dsn,writer_dsn,*,connect=None):
    """Internal read-only snapshot; return plan and its inputs, not public data."""
    if connect is None:
        from psycopg import connect
    with connect(source_dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='5s'")
        require(db.execute("SELECT current_database(),current_user").fetchone()==
                ("neondb","nova_atr_source_reader"),"SOURCE_IDENTITY")
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        if now.date()<f.ANCHOR:return result("BEFORE_FIRST_ENTRY"),None
        ds=list(reviewed_sessions(FIRST,now.date()))
        if now.date() not in ds:return result("NON_SESSION"),None
        opening=local(get_krx_calendar(now.date()).session_open(now.date().isoformat()).to_pydatetime())
        if not time(8,35)<=now.time() or now>=opening:return result("OUTSIDE_PREOPEN_WINDOW"),None
        raw=db.execute("SELECT day,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily ORDER BY day LIMIT 151").fetchall()
        require(len(raw)<=150,"ARCHIVE_CAP")
        scope=archive_scope(now,ds,raw)
        if not scope["source_metadata_ready"]:return result("SOURCE_NOT_READY"),None
        source_days=[[x[0],x[1]] for x in raw]
        source_times={x[0]:x[4] for x in raw}
    with connect(writer_dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='5s'")
        store.identity(db)
        require(db.execute(preflight.PERMISSIONS).fetchone()==(True,),"WRITER_SCOPE")
        actual=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        require(0<=(actual-now).total_seconds()<=30,"CLOCK_SCOPE")
        if db.execute(f"SELECT 1 FROM {store.TABLE} WHERE entry_day=%s",(now.date(),)).fetchone():
            return result("ALREADY_RECORDED"),None
        rows=db.execute(f"SELECT entry_day,prepared_at,entry_open,digest,packed,stored_at FROM {store.PARENT} ORDER BY entry_day LIMIT 61").fetchall()
    plan=make_plan(rows,ds,actual,opening,source_days,source_times)
    if plan["state"]!="PLAN_READY":return plan,None
    return plan,(rows,ds,source_days,source_times)

def submit(writer_dsn,plan,inputs,books,*,enabled=False,clock=None):
    """Only trusted internal callers with independently verified books.
    No automatic retry: a failed readback can mean the insert already committed.
    """
    if enabled is not True:return result("DISABLED",db_write=False)
    if not isinstance(plan,dict) or plan.get("state")!="PLAN_READY" or inputs is None:
        return result("PLAN_BLOCKED",db_write=False)
    try:
        rows,ds,days,times=inputs
        now=local((clock or (lambda:datetime.now(KST)))())
        opening=local(datetime.fromisoformat(plan["opening"]))
        prepared=local(datetime.fromisoformat(plan["prepared_at"]))
        fresh=make_plan(rows,ds,prepared,opening,days,times)
        if fresh!=plan:return result("PLAN_MISMATCH",db_write=False)
        if not 0<=(now-opening).total_seconds()<=receipt.POLICY["window_seconds"]:
            return result("OUTSIDE_ENTRY_WINDOW",db_write=False)
        if not isinstance(books,dict) or set(books)!=set(plan["symbols"]):
            return result("BOOK_COVERAGE_BLOCKED",db_write=False)
        got=receipt.freeze(rows,ds,now,days,times,books)
        if got["state"]!="RESEARCH_RECEIPT_READY":return result(got["state"],db_write=False)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return result("INPUT_BLOCKED",db_write=False)
    try:
        return store.persist(writer_dsn,rows,ds,now,days,times,books,enabled=True)
    except Exception:
        # Never retry or claim rollback: verify the immutable DB row separately.
        return result("WRITE_OR_READBACK_UNCERTAIN",db_write=None)
