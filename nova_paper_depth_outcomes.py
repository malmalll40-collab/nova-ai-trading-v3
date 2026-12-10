"""Read-only audit of immutable paper depth entries and fixed-capital rounds.
No live exit, provider, order, database write, or strategy promotion.
Missing rounds are never synthesized. Each round restarts with fixed capital.
"""
from datetime import datetime
import json,os,tempfile
from math import isfinite
from krx_publication import local,latest_published
from nova_paper_cloud_ledger import require,integer
import nova_evolution_forward_contract as f
from nova_evolution_forward_outcomes import read_batch as read_parent
import nova_paper_depth_store as store
import nova_paper_depth_preflight as preflight
import nova_paper_depth_exit_replay as exit_
from nova_atr_forward_source import BASE,FIRST,unpack,d
from nova_atr_forward_contract import PANEL_SHA,verify_panel
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_atr_history_cache import prewarm,load

CAPITAL=exit_.POLICY["capital"]
ARMS=tuple(f.POLICY["arms"])
CAP=60
AUDIT_FLAG="NOVA_PAPER_DEPTH_AUDIT_ENABLED"

def base(state):
    return dict(state=state,virtual_only=True,orders_enabled=False,db_write=False,
                provider_calls=0,signal_authorized=False,execution_authorized=False,
                ranking_authorized=False,actual_fill_verified=False,
                independent_performance_verified=False,account_mutation=False,
                policy_sha256=exit_.POLICY_SHA,capital_per_arm_round=CAPITAL,
                capital_basis="RESET_EACH_ROUND_NOT_COMPOUNDED",
                drawdown_scope="WORST_SINGLE_ROUND_DAILY_MARK_NOT_INTRADAY",
                comparison_order=[],rounds=[],arms={
                    a:dict(settled_rounds=0,filled=0,unfilled=0,wins=0,
                           pnl_krw=0,fees_krw=0,mean_round_return_pct=None,
                           win_pct=None,worst_round_daily_mdd_pct=None) for a in ARMS})

def evaluate(entries,parents,frames,sessions,now,hashes,times):
    require(isinstance(entries,list) and isinstance(parents,list) and
            len(entries)<=CAP and len(parents)<=CAP,"ROW_CAP")
    require(isinstance(now,datetime) and now.utcoffset() is not None,"CLOCK")
    now=local(now)
    p_days=[x[0] for x in parents];e_days=[x[0] for x in entries]
    require(p_days==sorted(set(p_days)) and e_days==sorted(set(e_days))
            and set(e_days)<=set(p_days),"ROUND_IDENTITY")
    report=base("NO_DEPTH_ENTRIES" if not entries else "DEPTH_OUTCOMES_RESEARCH_ONLY")
    report.update(parent_batches=len(parents),entry_records=len(entries),
                  settled_rounds=0,pending_rounds=0,blocked_rounds=0,
                  missing_entry_rounds=0)
    if not parents:return report
    ds=f.days_checked(sessions)
    by={x[0]:x for x in entries}
    for i,parent in enumerate(parents):
        day=parent[0]
        require(day in ds and local(parent[-1])<=now,"PARENT_CLOCK")
        read_parent(parent)
        info=dict(entry_day=day.isoformat(),state="PENDING_ENTRY_WINDOW")
        report["rounds"].append(info)
        if day not in by:
            if (now-local(parent[2])).total_seconds()>60:
                info["state"]="MISSING_ENTRY_RECORD";report["missing_entry_rounds"]+=1
            continue
        row=by[day]
        require(local(row[-1])<=now,"ENTRY_CLOCK")
        try:
            out=store.audit(row,parents[:i+1],frames,ds,now,hashes,times)
            require(out["orders_enabled"] is False and out["db_write"] is False,"SCOPE")
        except Exception:
            out=dict(state="REPLAY_BLOCKED")
        info["state"]=out["state"]
        if out["state"]=="PENDING_MATURITY":
            report["pending_rounds"]+=1;continue
        if out["state"]!="SETTLED_RESEARCH_ONLY":
            report["blocked_rounds"]+=1;continue
        # Validate every arm before adding any result from this round.
        require(set(out["arms"])==set(ARMS),"ARM_SCOPE")
        sums={}
        for a in ARMS:
            x=out["arms"][a];positions=x["positions"]
            require(integer(x["filled"],0,5) and integer(x["unfilled"],0,5)
                    and len(positions)==x["filled"] and x["filled"]+x["unfilled"]<=5,"COUNTS")
            pnl=sum(p["pnl_krw"] for p in positions)
            fees=sum(p["entry_fee"]+p["exit_fee"] for p in positions)
            dd=x["daily_mark_mdd_pct"]
            require(pnl==x["pnl_krw"] and fees==x["fees"]
                    and x["equity_curve"][-1]["equity"]==CAPITAL+pnl
                    and isfinite(dd) and -100<=dd<=0,"RECONCILE")
            sums[a]=dict(filled=x["filled"],unfilled=x["unfilled"],
                         wins=sum(p["pnl_krw"]>0 for p in positions),
                         pnl_krw=pnl,fees_krw=fees,daily_mark_mdd_pct=dd,
                         round_return_pct=100*pnl/CAPITAL)
        info["arms"]=sums;report["settled_rounds"]+=1
        for a,x in sums.items():
            s=report["arms"][a]
            s["settled_rounds"]+=1
            for k in ("filled","unfilled","wins","pnl_krw","fees_krw"):s[k]+=x[k]
            prev=s["worst_round_daily_mdd_pct"]
            s["worst_round_daily_mdd_pct"]=x["daily_mark_mdd_pct"] if prev is None else min(prev,x["daily_mark_mdd_pct"])
    for s in report["arms"].values():
        n=s["settled_rounds"]
        s["mean_round_return_pct"]=100*s["pnl_krw"]/(CAPITAL*n) if n else None
        s["win_pct"]=100*s["wins"]/s["filled"] if s["filled"] else None
    if report["blocked_rounds"] or report["missing_entry_rounds"]:
        report["state"]="INCOMPLETE_DEPTH_RESEARCH"
    return report

def run(source_dsn,writer_dsn,*,connect=None,cache_root=None,evaluator=None):
    evaluator=evaluate if evaluator is None else evaluator
    if connect is None:
        from psycopg import connect
    with connect(writer_dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='10s'")
        store.identity(db)
        require(db.execute(preflight.PERMISSIONS).fetchone()==(True,),"WRITER_SCOPE")
        clock=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        parents=db.execute(f"SELECT entry_day,prepared_at,entry_open,digest,packed,stored_at FROM {store.PARENT} ORDER BY entry_day LIMIT 61").fetchall()
        entries=db.execute(f"SELECT entry_day,entry_open,observed_at,batch_digest,digest,packed,stored_at FROM {store.TABLE} ORDER BY entry_day LIMIT 61").fetchall()
    require(len(parents)<=CAP and len(entries)<=CAP,"ROW_CAP")
    if not parents and not entries:
        return evaluator([],[],{},[],clock,[],{})
    ds=list(reviewed_sessions(FIRST,clock.date()))
    if not entries:
        return evaluator([],parents,{},ds,clock,[],{})
    if cache_root is None:
        with tempfile.TemporaryDirectory(prefix="nova-depth-audit-") as tmp:
            return restore_and_evaluate(source_dsn,parents,entries,clock,ds,tmp,connect,evaluator=evaluator)
    return restore_and_evaluate(source_dsn,parents,entries,clock,ds,cache_root,connect,evaluator=evaluator)

def restore_and_evaluate(source_dsn,parents,entries,clock,ds,cache_root,connect,*,evaluator=None):
    evaluator=evaluate if evaluator is None else evaluator
    import pandas as pd
    warm=prewarm(source_dsn,cache_root)
    require(warm["state"] in ("VERIFIED_CACHE_CREATED","VERIFIED_CACHE_REUSED")
            and warm["observed_sessions"]==729 and warm["panel_sizes"]=={"KOSPI":400,"KOSDAQ":400},"CACHE")
    frames,old_days,chosen=load(source_dsn,cache_root)
    for m in PANEL_SHA:verify_panel(m,chosen[m])
    with connect(source_dsn,connect_timeout=8) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='20s'")
        require(db.execute("SELECT current_database(),current_user").fetchone()==
                ("neondb","nova_atr_source_reader"),"SOURCE_IDENTITY")
        require(db.execute("SELECT has_table_privilege(current_user,'nova_krx_daily_v1.daily','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()==(False,),"SOURCE_WRITE_PRIVILEGE")
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        require(now>=clock and now.date()==clock.date(),"CLOCK_SCOPE")
        pub=latest_published(now,ds)
        require(pub is not None and old_days==[x.strftime("%Y%m%d") for x in ds if x<=BASE],"HISTORY_CALENDAR")
        days=[x.strftime("%Y%m%d") for x in ds if BASE<x<=pub]
        require(len(days)<=150,"HISTORY_CAP")
        prior=dict(d.BASE_COUNTS);hashes=[];times={};parts={m:[] for m in PANEL_SHA}
        for day in days:
            row=db.execute("SELECT day,body,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily WHERE day=%s",(day,)).fetchone()
            if row is None:return dict(base("OUTCOME_ARCHIVE_BLOCKED"),entry_records=len(entries),parent_batches=len(parents))
            data,prior,h=unpack(row,day,prior,now)
            hashes.append([day,h]);times[day]=row[-1]
            for m in PANEL_SHA:parts[m].append(data[m][data[m].code.isin(chosen[m])])
        frames={m:pd.concat([frames[m],*parts[m]],ignore_index=True) for m in PANEL_SHA}
    return evaluator(entries,parents,frames,ds,now,hashes,times)

def guarded(env=None):
    env=os.environ if env is None else env
    if env.get(AUDIT_FLAG)!="1":return base("AUDIT_DISABLED")
    source=env.get("NOVA_ATR_SOURCE_READ_DSN","")
    writer=env.get(preflight.KEY,"")
    require(bool(source and writer),"CONFIG_MISSING")
    return run(source,writer)

if __name__=="__main__":
    try:print(json.dumps(guarded(),allow_nan=False),flush=True)
    except Exception as e:
        print(json.dumps(dict(base("AUDIT_BLOCKED"),error_type=type(e).__name__)),flush=True)
        raise SystemExit(1) from None
