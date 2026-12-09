"""Read-only bridge from persisted NOVA evolution observations to paper candidates.

This is candidate selection, not a live order engine or portfolio return.
Selection is fixed lexicographic market/code order, not a learned ranking.
Never create retrospective observations or turn unavailable slots into no-signal.
"""
from datetime import datetime
from collections import Counter
import nova_evolution_forward_contract as f
import nova_evolution_forward_outcomes as o
from krx_publication import local,latest_published
from nova_paper_cloud_ledger import require,integer

POLICY=dict(version="PAPER_EVOLUTION_CANDIDATES_V1",max_positions=5,
            selection="FIXED_MARKET_CODE_ORDER_NOT_PREDICTIVE",
            entry="ORIGINAL_FROZEN_EVOLUTION_ARMS",
            cost_bps_per_side=30,hold=5,virtual_only=True,orders_enabled=False)
POLICY_SHA=f.digest(POLICY)

def build(rows,sessions,now,source_days,source_times):
    """Stored DB row format follows evolution read_batch; caller verifies source.
    Accepts only already persisted receipts and matching archive prefixes.
    No future bars, no live provider, no DB writes, no generated trading signals.
    """
    ds=f.days_checked(sessions)
    require(isinstance(now,datetime) and now.utcoffset() is not None,"CLOCK")
    now=local(now)
    require(isinstance(rows,list) and len(rows)<=60,"BATCH_CAP")
    require(isinstance(source_days,list) and all(isinstance(x,list) and len(x)==2 and f.valid_hash(x[1]) for x in source_days),"SOURCE")
    keys=[x[0] for x in source_days]
    require(keys==sorted(set(keys)) and isinstance(source_times,dict) and set(source_times)==set(keys),"SOURCE")
    prior=None;rounds=[]
    for row in rows:
        q=o.read_batch(row);stored=local(row[-1])
        day=row[0]
        require(stored<=now and day in ds,"CLOCK_OR_CALENDAR")
        j=ds.index(day)
        require(j>0 and j>=ds.index(f.ANCHOR) and (j-ds.index(f.ANCHOR))%f.POLICY["step_sessions"]==0,"ANCHOR")
        require(prior is None or j-prior>=f.H,"OVERLAP")
        prior=j
        require(q["asof"]==ds[j-1].isoformat() and latest_published(stored,ds)==ds[j-1],"PUBLICATION")
        prefix=[x for x in source_days if x[0]<=q["asof"].replace("-","")]
        require(prefix==q["source_days"] and all(local(source_times[d])<=stored for d,_ in prefix),"SOURCE_REVISION_OR_LATE")
        slots=[];unavailable=[]
        for market,report in q["reports"].items():
            slots.extend((market,x) for x in report["receipts"])
            unavailable.extend((market,c) for c in report["unavailable"])
        require(len(slots)+len(unavailable)==sum(r["panel_count"] for r in q["reports"].values()),"COVERAGE")
        slots.sort(key=lambda z:(z[0],z[1]["code"]))
        arms={}
        for arm in f.POLICY["arms"]:
            eligible=[(m,x) for m,x in slots if arm in x["arms"]]
            chosen=eligible[:POLICY["max_positions"]]
            arms[arm]=dict(eligible=len(eligible),not_selected=len(eligible)-len(chosen),no_signal=len(slots)-len(eligible),
                unavailable=len(unavailable),candidates=[
                    dict(market=m,code=x["code"],receipt_sha256=x["receipt_sha256"],
                         signal_day=x["signal_day"],entry_day=x["entry_day"],
                         observed_at=x["observed_at"],next_open_at=x["next_open_at"],
                         reference=x["close"],atr=x["atr"],regime=x["regime"],arm=arm)
                    for m,x in chosen])
        # The two breakout entry policies must receive the same selected stocks.
        a,b=f.POLICY["arms"][:2]
        require([x["receipt_sha256"] for x in arms[a]["candidates"]]==[x["receipt_sha256"] for x in arms[b]["candidates"]],"PAIR_SELECTION")
        rounds.append(dict(entry_day=q["entry_day"],asof=q["asof"],batch_digest=row[3],
                           covered=len(slots),unavailable=len(unavailable),arms=arms,
                           cohort_complete=not unavailable))
    return dict(state="CANDIDATES_RESEARCH_ONLY" if rounds else "NO_OBSERVATION_BATCHES",
                policy_sha256=POLICY_SHA,policy=POLICY.copy(),rounds=rounds,
                observed_batches=len(rounds),virtual_only=True,orders_enabled=False,
                ranking_authorized=False,signal_authorized=False,execution_authorized=False,
                independent_performance_verified=False,provider_calls=0,db_write=False)

def read_only(dsn,sessions,now,source_days,source_times):
    """Dedicated existing writer credential used solely in read-only transaction."""
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='10s'")
        require(db.execute("SELECT current_database(),current_user").fetchone()==("nova_research","nova_evolution_writer"),"READER_IDENTITY")
        clock=db.execute("SELECT clock_timestamp()").fetchone()[0]
        require(abs((local(clock)-local(now)).total_seconds())<=120,"CLOCK")
        rows=db.execute("SELECT entry_day,prepared_at,entry_open,digest,packed,stored_at FROM nova_evolution_forward_v1.evidence ORDER BY entry_day LIMIT 61").fetchall()
        return build(rows,sessions,clock,source_days,source_times)
