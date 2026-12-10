"""Fixed exploratory audit of side/recovery signal scarcity.
Read-only offline replay, not production parity, independent holdout or orders.
The new hypotheses are frozen before this replay; past data was already used.
"""
from collections import defaultdict
from datetime import datetime
import json,os,tempfile
import numpy as np
import pandas as pd
from nova_signal_evolution_batch import features
from nova_atr_reversal_research import segments
from nova_atr_forward_contract import PANEL_SHA,verify_panel,STOCK_SHA
from nova_atr_forward_source import BASE,FIRST,unpack,d
from nova_atr_down_index_source import read_seed,positive
from nova_atr_history_cache import prewarm,load
from nova_atr_reviewed_calendar import reviewed_sessions
from krx_publication import local,latest_published
from nova_evolution_forward_contract import digest
from nova_paper_cloud_ledger import require

MARKETS=tuple(PANEL_SHA)
RULES=("breakout","down_reclaim","side_release","transition",
       "failed_bear_reclaim","compression_reversal",
       "recovery_reclaim","recovery_breakout","side_rs_release")
REGIMES=("A","D","S","V","U")
H=5
PHASES=("formation","historical_review","recent_gap")
POLICY=dict(version="REGIME_GAP_RECOVERY_AUDIT_V1",rules=list(RULES),
    horizon=H,cost_bps_per_side=30,formation_end="20251231",
    recent_start="20261101",recent_down_sessions=10,
    recovery_ret20_improvement_pp=2,relative_strength_min=0,
    volume_ratio=1.2,maximum_extension_atr=2.5,
    panel="FIXED_400_PER_MARKET",signal_authorized=False,orders_enabled=False)
POLICY_SHA=digest(POLICY)

def phase(day):
    return "formation" if day<="20251231" else "historical_review" if day<"20261101" else "recent_gap"

def masks(g,idx):
    base,state,atr,safe=features(g,idx)
    c=g.close;prev=c.shift();ema=c.ewm(span=20,adjust=False).mean()
    vr=g.vol/g.vol.shift().rolling(20).mean()
    # Index strictly lags stock signal session. No entry/future prices.
    prior=g.day.map(idx).shift();r20=prior/prior.shift(20)-1
    had_down=state.eq("D").shift(1,fill_value=False).rolling(10,min_periods=10).max().eq(1)
    recovering=(had_down & state.isin(("D","S")) &
                (r20-r20.shift(5)>=.02) &
                (prior>prior.shift().rolling(5).max()))
    rs=c/c.shift(20)-1-r20
    reclaim=(prev<=ema.shift())&(c>ema)&(c>prev)
    width=4*c.rolling(20).std(ddof=0)/c.rolling(20).mean()
    quiet=width.shift()<=width.shift().rolling(40).quantile(.25)
    # Same safe universe as existing rules; independent of old MA20>MA50 gate.
    extra=dict(recovery_reclaim=recovering&reclaim&(rs>0)&(vr>=1.2),
               recovery_breakout=recovering&(c>g.high.shift().rolling(10).max())&(rs>0)&(vr>=1.2),
               side_rs_release=state.eq("S")&quiet&(c>g.high.shift().rolling(10).max())&(rs>0)&(vr>=1.2))
    for k,v in extra.items():base[k]=v.fillna(False)&safe
    return base[list(RULES)],state,safe

def blank():
    return dict(eligible=0,clean_opportunities=0,signals=0,known_signals=0,
                captured_clean=0,entries=0,resolved=0,pending=0,unknown=0,
                split_boundary=0,wins=0,rise3=0,adverse5=0,net_sum=0.)

def replay_segment(g,idx,market,days,stats,daily,last):
    if len(g)<66:return
    m,state,safe=masks(g,idx)
    dates=g.day.to_numpy();seq=g.seq.to_numpy();code=str(g.code.iloc[0])
    o=g.open.to_numpy(float);c=g.close.to_numpy(float);lo=g.low.to_numpy(float)
    # One next-open 5-session outcome for every rule; fixed cost, no future
    # data in masks. Daily opportunity counts are separate from dedup entries.
    for i in np.flatnonzero(safe.to_numpy()):
        day=str(dates[i]);s=int(seq[i]);ph=phase(day);reg=str(state.iloc[i])
        require(reg in REGIMES,"REGIME")
        if s+H>=len(days):status="pending"
        elif phase(days[s+H])!=ph:status="split_boundary"
        elif i+H>=len(g):status="unknown"
        else:status="resolved"
        net=mae=None
        if status=="resolved":
            net=100*(c[i+H]*.997/(o[i+1]*1.003)-1)
            mae=100*(lo[i+1:i+H+1].min()/o[i+1]-1)
            require(np.isfinite(net) and np.isfinite(mae),"OUTCOME")
        clean=status=="resolved" and net>=3 and mae>-5
        selected=m.iloc[i].to_numpy(bool)
        if day>=POLICY["recent_start"]:
            z=daily.setdefault((day,market),dict(eligible=0,signals={r:0 for r in RULES}))
            z["eligible"]+=1
            for rule,hit in zip(RULES,selected):z["signals"][rule]+=int(hit)
        for rule,hit in zip(RULES,selected):
            key=(market,code,rule)
            admit=bool(hit) and s>last.get(key,-1)
            if admit:last[key]=s+H
            for group in (reg,"all"):
                q=stats[(market,ph,group,rule)]
                q["eligible"]+=1;q["clean_opportunities"]+=int(clean)
                q["signals"]+=int(hit)
                q["known_signals"]+=int(hit and status=="resolved")
                q["captured_clean"]+=int(hit and clean)
                if not admit:continue
                q["entries"]+=1;q[status]+=1
                if status=="resolved":
                    q["wins"]+=int(net>0);q["rise3"]+=int(net>=3)
                    q["adverse5"]+=int(mae<=-5);q["net_sum"]+=float(net)

def summary(q):
    require(q["entries"]==sum(q[k] for k in ("resolved","pending","unknown","split_boundary")),"DENOMINATOR")
    n=q["resolved"];k=q["known_signals"];op=q["clean_opportunities"]
    require(q["captured_clean"]<=min(k,op) and k<=q["signals"]<=q["eligible"],"COVERAGE")
    def ratio(a,b):return 100*a/b if b else None
    return dict(q,mean_net_pct=q["net_sum"]/n if n else None,
                win_pct=ratio(q["wins"],n),rise3_pct=ratio(q["rise3"],n),
                adverse5_pct=ratio(q["adverse5"],n),
                clean_precision_known_pct=ratio(q["captured_clean"],k),
                clean_recall_known_pct=ratio(q["captured_clean"],op),
                unknown_minus100_sensitivity_pct=(q["net_sum"]-100*q["unknown"])/(n+q["unknown"]) if n+q["unknown"] else None,
                sparse_sample=n<30)

def evaluate(frames,idx,days,*,chosen=None):
    require(days==sorted(set(days)) and len(days)>=66 and len(days)<=900,"CALENDAR")
    require(set(frames)==set(idx)==set(MARKETS),"MARKETS")
    if chosen is not None:
        require(set(chosen)==set(MARKETS),"PANEL")
        for m in MARKETS:verify_panel(m,chosen[m])
    stats=defaultdict(blank);daily={};last={}
    for market in MARKETS:
        require(set(idx[market])==set(days),"INDEX_SCOPE")
        require(all(np.isfinite(x) and x>0 for x in idx[market].values()),"INDEX_NUMBER")
        q=frames[market]
        if chosen is not None:require(q.code.isin(chosen[market]).all(),"STOCK_SCOPE")
        for g in segments(q,days):
            replay_segment(g,idx[market],market,days,stats,daily,last)
    report=dict(state="HISTORICAL_RESEARCH_ONLY",policy_sha256=POLICY_SHA,
        first_day=days[0],last_day=days[-1],sessions=len(days),
        historical_reuse=True,independent_holdout=False,production_parity=False,
        provider_calls=0,db_write=False,signal_authorized=False,orders_enabled=False,
        ranking_authorized=False,results=[],recent_daily=[])
    for m in MARKETS:
        for ph in PHASES:
            for reg in (*REGIMES,"all"):
                for rule in RULES:
                    report["results"].append(dict(market=m,phase=ph,regime=reg,rule=rule,**summary(stats[(m,ph,reg,rule)])))
    for day in [d for d in days if d>=POLICY["recent_start"]]:
        for m in MARKETS:
            z=daily.get((day,m))
            report["recent_daily"].append(dict(day=day,market=m,
                status="COVERED_SAMPLE" if z else "NO_ELIGIBLE_SAMPLE",
                eligible=z["eligible"] if z else 0,signals=z["signals"] if z else None))
    return report

def run(dsn,*,extra_evaluator=None):
    import psycopg
    with tempfile.TemporaryDirectory(prefix="nova-regime-gap-") as tmp:
        warm=prewarm(dsn,tmp)
        require(warm["observed_sessions"]==729 and warm["panel_sizes"]=={"KOSPI":400,"KOSDAQ":400},"CACHE")
        frames,old,chosen=load(dsn,tmp)
        with psycopg.connect(dsn,connect_timeout=8) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            db.execute("SET LOCAL statement_timeout='25s'")
            require(db.execute("SELECT current_database(),current_user").fetchone()==("neondb","nova_atr_source_reader"),"SOURCE_IDENTITY")
            require(db.execute("SELECT has_table_privilege(current_user,'nova_krx_daily_v1.daily','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()==(False,),"SOURCE_WRITE_PRIVILEGE")
            now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
            ds=list(reviewed_sessions(FIRST,now.date()));published=latest_published(now,ds)
            require(published is not None and old==[x.strftime("%Y%m%d") for x in ds if x<=BASE],"CALENDAR")
            idx=read_seed(db,old);prior=dict(d.BASE_COUNTS);proofs=[];missing=[];parts={m:[] for m in MARKETS}
            required=[x.strftime("%Y%m%d") for x in ds if BASE<x<=published]
            require(len(required)<=150,"ARCHIVE_CAP")
            for day in required:
                row=db.execute("SELECT day,body,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily WHERE day=%s",(day,)).fetchone()
                if row is None:
                    missing=required[len(proofs):];break
                data,prior,h=unpack(row,day,prior,now)
                closes=row[4].get("index_close")
                require(isinstance(closes,dict) and set(closes)==set(MARKETS),"INDEX")
                for m in MARKETS:
                    idx[m][day]=positive(closes[m])
                    parts[m].append(data[m][data[m].code.isin(chosen[m])])
                proofs.append([day,h])
            frames={m:pd.concat([frames[m],*parts[m]],ignore_index=True) for m in MARKETS}
        report=evaluate(frames,idx,old+[x[0] for x in proofs],chosen=chosen)
        report.update(archive_sha256=digest(dict(history=STOCK_SHA,days=proofs)),
                      archive_coverage="CONTIGUOUS_PREFIX_ONLY",missing_or_after_gap=missing,
                      published_through=published.isoformat(),fixed_panel_per_market=400)
        if extra_evaluator is not None:
            report['reversal_v2']=extra_evaluator(frames,idx,old+[x[0] for x in proofs],chosen=chosen)
        return report

if __name__=="__main__":
    try:
        dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN","")
        require(bool(dsn),"SOURCE_CONFIGURATION")
        print(json.dumps(run(dsn),allow_nan=False),flush=True)
    except Exception as e:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(e).__name__,
                              orders_enabled=False,signal_authorized=False)),flush=True)
        raise SystemExit(1) from None
