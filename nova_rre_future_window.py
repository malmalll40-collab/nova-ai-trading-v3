"""Predeclared temporal evaluation window, no interim performance inspection.

A later archive replay is not a contemporaneous signal log. Keep all parent
rules, costs, safe universe and original cooldown. No automatic promotion.
"""
import os,json
from collections import defaultdict,Counter
import nova_regime_reversal_v2 as v2
import nova_regime_reversal_v6 as v6
import nova_regime_reversal_v4 as v4
import nova_rre_path_diagnostic as path
from nova_rre_exit_audit import net
from nova_evolution_forward_contract import digest
from nova_paper_cloud_ledger import require

START="20261214"
SIGNAL_SESSIONS=60
FOLLOWUP=5
SOURCE_COMMIT="e77e8e24dbda088736dd4697dfab03a86aadc39b"
POLICY=dict(version="RRE_FUTURE_WINDOW_V1",start=START,signal_sessions=SIGNAL_SESSIONS,
    outcome_sessions=FOLLOWUP,source_commit=SOURCE_COMMIT,parent_policy_sha256=digest(v6.POLICY),
    path_policy_sha256=digest(path.POLICY),panel="FIXED_400_PER_MARKET",
    minimum_resolved=30,minimum_signal_days=15,minimum_up_first_pct=50,
    primary="STRESS50_UP_FIRST_VS_GROSS_DOWN5",no_interim_performance=True,
    no_threshold_retuning=True,contemporaneous_signal_log=False,
    independent_holdout_verified=False,signal_authorized=False,orders_enabled=False)

def scope(days):
    require(days==sorted(set(days)),"WINDOW_CALENDAR")
    future=[d for d in days if d>=START]
    return future[:SIGNAL_SESSIONS],future[:SIGNAL_SESSIONS+FOLLOWUP]

class Audit:
    def __init__(self,signal_days):
        self.days=set(signal_days);self.rows=defaultdict(list);self.paths=defaultdict(list)
    def observe(self,market,code,day,rule,status,net0,mae,g,i,m):
        if day not in self.days:return
        require(status in ("resolved","unknown","split_boundary"),"WINDOW_STATUS")
        stress=None
        if status=="resolved":
            bars=g[["open","high","low","close"]].iloc[i+1:i+6].to_numpy(float)
            e=float(bars[0,0]);x=float(bars[-1,3])
            require(abs(net(e,x,30)-float(net0))<1e-9,"WINDOW_BASELINE")
            q=path.inspect(bars)
            require(abs(q[5]["mae_gross_pct"]-float(mae))<1e-9,"WINDOW_MAE")
            stress=net(e,x,50);self.paths[(market,rule)].append(q)
        self.rows[(market,rule)].append((day,status,net0,stress,mae))
    def report(self):
        out=[]
        for market in v2.v1.MARKETS:
            for rule in v6.RULES:
                k=(market,rule);rows=self.rows[k]
                control="down_reclaim_control" if v6.TARGETS[rule]=="D" else "side_release_control"
                q=v4.describe(rows,self.rows[(market,control)])
                require(q["resolved"]==len(self.paths[k]),"WINDOW_RECONCILE")
                h=path.summarize(self.paths[k],q["unknown"]+q["split_boundary"]+q["pending"])[2]
                # All-entry lower bound treats ambiguity and unresolved as not proven.
                first=h["up_first_lower_bound_all_entries_pct"]
                gate=bool(q["resolved"]>=30 and q["signal_days"]>=15 and first is not None and first>=50 and
                    all(q[s] is not None and q[s]>0 for s in ("stress50_mean_pct","stress50_top5_removed_mean_pct","median_pct","equal_day_stress_mean_pct")))
                out.append(dict(market=market,rule=rule,descriptive_gate=gate,performance=q,first_touch=h))
        return out

def evaluate(frames,idx,days,*,chosen=None):
    signal,all_future=scope(days)
    common=dict(policy=POLICY,policy_sha256=digest(POLICY),
        signal_sessions_available=len(signal),required_signal_sessions=SIGNAL_SESSIONS,
        total_future_sessions_available=len(all_future),required_total_future_sessions=SIGNAL_SESSIONS+FOLLOWUP,
        contemporaneous_signal_log=False,independent_holdout_verified=False,
        signal_authorized=False,ranking_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)
    if len(all_future)<SIGNAL_SESSIONS+FOLLOWUP:
        return dict(common,state="WINDOW_NOT_MATURE",results=None)
    cutoff=all_future[-1];bounded=[d for d in days if d<=cutoff];keep=set(bounded)
    f={m:q[q.day.isin(keep)].copy() for m,q in frames.items()}
    ix={m:{d:idx[m][d] for d in bounded} for m in idx}
    a=Audit(signal)
    v2.compare(f,ix,bounded,chosen=chosen,mask_fn=v6.masks,rules=v6.RULES,targets=v6.TARGETS,
        policy=v6.POLICY,observer=a.observe)
    return dict(common,state="FIXED_WINDOW_REPLAY_COMPLETE",first_signal_day=signal[0],
        last_signal_day=signal[-1],last_outcome_day=cutoff,results=a.report())

if __name__=="__main__":
    try:
        dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN","")
        require(bool(dsn),"SOURCE_CONFIGURATION")
        p=v2.v1.run(dsn,extra_evaluator=evaluate)
        q=p["reversal_v2"]
        q.update(source_archive_sha256=p["archive_sha256"],published_through=p["published_through"],
            missing_or_after_gap=p["missing_or_after_gap"],last_contiguous_day=p["last_day"])
        # Never output the surrounding retrospective results.
        print(json.dumps(q,allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(exc).__name__,orders_enabled=False,signal_authorized=False)),flush=True)
        raise SystemExit(1) from None
