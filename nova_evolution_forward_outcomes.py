"""Read-only maturity evaluation for immutable evolution observation batches.
No outcome writes, provider calls, scheduler or signal promotion.
"""
import hashlib,json,math
from datetime import date
from collections import Counter
import pandas as pd
import nova_evolution_forward_contract as f
from nova_evolution_forward_batch import validate,MAX_BYTES
from nova_evolution_forward_store import TABLE
from nova_atr_forward_contract import PANEL_SHA,STOCK_SHA,verify_panel
from nova_atr_reversal_research import segments
from nova_atr_forward_source import BASE,FIRST,unpack,d
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_atr_history_cache import load
from krx_publication import local,latest_published

def read_batch(row):
    day,prepared,opening,h,packed,stored=row
    raw=bytes(packed)
    if not 0<len(raw)<=MAX_BYTES or hashlib.sha256(raw).hexdigest()!=h:raise ValueError("BATCH_DIGEST")
    q=json.loads(raw)
    now,op,canonical,digest=validate(q)
    if canonical!=raw or digest!=h or now!=prepared or op!=opening or day!=op.date() or not now<=local(stored)<op or (stored-now).total_seconds()>120:raise ValueError("BATCH_RECEIPT")
    return q

def replay(q,frames,sessions,now,hashes,times,stored,*,selected_receipts=None):
    validate(q);ds=f.days_checked(sessions)
    pub=latest_published(now,ds)
    entry=date.fromisoformat(q["entry_day"])
    if pub is None or entry not in ds:raise ValueError("CALENDAR")
    j=ds.index(entry)
    if j<1 or (j-ds.index(f.ANCHOR))%f.POLICY["step_sessions"] or ds[j-1].isoformat()!=q["asof"]:raise ValueError("ANCHOR")
    source=[x for x in hashes if x[0]<=q["asof"].replace("-","")]
    if source!=q["source_days"] or any(times[day]>stored for day,_ in source):raise ValueError("SOURCE_REVISION_OR_LATE")
    mature=j+f.H-1<len(ds) and pub>=ds[j+f.H-1]
    days=[x.strftime("%Y%m%d") for x in ds if x<=pub]
    if mature:days=days[:j+f.H]
    sh=f.digest(dict(history=STOCK_SHA,days=[x for x in hashes if x[0]<=days[-1]]))
    rows=[]
    for m,report in q["reports"].items():
        targets={x["code"]:x for x in report["receipts"] if x["arms"] and (selected_receipts is None or x["receipt_sha256"] in selected_receipts)}
        ends={}
        if mature and targets:
            g=frames[m];g=g[g.code.isin(targets)&g.day.isin(days)]
            for s in segments(g,days) if not g.empty else ():
                if s.day.iloc[-1]==days[-1]:ends[str(s.code.iloc[0])]=s
        for code,x in targets.items():
            if not mature:
                rr=[dict(arm=a,status="pending",net_pct=None) for a in x["arms"]]
            else:
                result=f.settle(x,ends.get(code,pd.DataFrame()),ds,now,sh)
                rr=result["results"]
            rows.extend(dict(entry_day=q["entry_day"],market=m,code=code,regime=x["regime"],receipt_sha256=x["receipt_sha256"],**v) for v in rr)
    return rows

def summarize(rows):
    ids=[(x["entry_day"],x["market"],x["code"],x["arm"]) for x in rows]
    if len(ids)!=len(set(ids)) or any(x["arm"] not in f.POLICY["arms"] for x in rows):raise ValueError("IDENTITY")
    out={}
    for arm in f.POLICY["arms"]:
        z=[x for x in rows if x["arm"]==arm];c=Counter(x["status"] for x in z)
        if set(c)-{"resolved","unknown","no_fill","pending"}:raise ValueError("STATUS")
        done=[x["net_pct"] for x in z if x["status"]=="resolved"]
        if any(not math.isfinite(v) for v in done) or any(x["net_pct"] is not None for x in z if x["status"]!="resolved"):raise ValueError("OUTCOME")
        n=len(done);u=c["unknown"];nf=c["no_fill"]
        out[arm]=dict(observed=len(z),resolved=n,unknown=u,no_fill=nf,pending=c["pending"],positive=sum(v>0 for v in done),rise3=sum(v>=3 for v in done),loss5=sum(v<=-5 for v in done),mean_net_pct=sum(done)/n if n else None,win_pct=100*sum(v>0 for v in done)/n if n else None,unknown_minus100_per_mature_event_pct=(sum(done)-100*u)/(n+u+nf) if n+u+nf else None)
    return out

REGIMES=("A","D","S","V","U")
def regime_summary(rows,batches):
    """Descriptive, frozen observation-time regimes; never reclassify from outcomes.
    Denominator is all covered slots, including no-signal and unavailable slots.
    """
    summarize(rows)
    coverage={m:dict(panel_slots=0,unavailable=0,regimes={r:dict(covered=0,signal_slots=0) for r in REGIMES}) for m in PANEL_SHA}
    expected={}
    for q in batches:
        validate(q)
        for m,report in q["reports"].items():
            c=coverage[m];c["panel_slots"]+=report["panel_count"];c["unavailable"]+=len(report["unavailable"])
            for x in report["receipts"]:
                regime=x["regime"]
                if regime not in REGIMES:raise ValueError("REGIME")
                c["regimes"][regime]["covered"]+=1
                c["regimes"][regime]["signal_slots"]+=bool(x["arms"])
                for arm in x["arms"]:
                    key=(q["entry_day"],m,x["code"],arm)
                    if key in expected:raise ValueError("DUPLICATE_OBSERVATION")
                    expected[key]=(regime,x["receipt_sha256"])
    actual={(x["entry_day"],x["market"],x["code"],x["arm"]):(x["regime"],x["receipt_sha256"]) for x in rows}
    if actual!=expected:raise ValueError("OUTCOME_COVERAGE")
    by={}
    for m in PANEL_SHA:
        c=coverage[m]
        if c["panel_slots"]!=c["unavailable"]+sum(v["covered"] for v in c["regimes"].values()):raise ValueError("SLOT_COVERAGE")
        by[m]={}
        for r in REGIMES:
            z=[x for x in rows if x["market"]==m and x["regime"]==r]
            if not c["regimes"][r]["covered"]:continue
            by[m][r]=dict(**c["regimes"][r],arms=summarize(z),paired_entry=paired_entry(z))
    return dict(coverage=coverage,by_market_regime=by,paired_entry_all=paired_entry(rows),
                regime_basis="FROZEN_SIGNAL_TIME_LAGGED_INDEX",descriptive_only=True,
                signal_authorized=False,orders_enabled=False)

def paired_entry(rows):
    """Same breakout event, two fixed entry policies; no unpaired fill bias.
    No-fill contributes zero only to per-opportunity accounting. Unknowns are
    explicitly excluded from complete pairs, with separate -100% sensitivity.
    """
    a,b=f.POLICY["arms"][:2]
    groups={}
    for x in rows:
        if x["arm"] not in (a,b):continue
        k=(x["entry_day"],x["market"],x["code"])
        pair=groups.setdefault(k,{})
        if x["arm"] in pair:raise ValueError("DUPLICATE_PAIR")
        pair[x["arm"]]=x
    pending=unknown=complete=filled=no_fill=0;filled_diff=[];all_diff=[];stress=[]
    for pair in groups.values():
        if set(pair)!={a,b}:raise ValueError("UNPAIRED_BREAKOUT")
        x,y=pair[a],pair[b]
        if x.get("receipt_sha256")!=y.get("receipt_sha256") or x.get("regime")!=y.get("regime"):raise ValueError("PAIR_IDENTITY")
        u,v=x["status"],y["status"]
        if u=="pending" or v=="pending":
            if (u,v)!=("pending","pending"):raise ValueError("PAIR_MATURITY")
            pending+=1;continue
        if u not in ("resolved","unknown") or v not in ("resolved","unknown","no_fill"):raise ValueError("PAIR_STATUS")
        def value(row):
            return -100. if row["status"]=="unknown" else 0. if row["status"]=="no_fill" else float(row["net_pct"])
        delta=value(y)-value(x);stress.append(delta)
        if "unknown" in (u,v):unknown+=1;continue
        complete+=1;all_diff.append(delta)
        if v=="no_fill":no_fill+=1
        else:filled+=1;filled_diff.append(delta)
    def mean(z):return sum(z)/len(z) if z else None
    return dict(events=len(groups),pending=pending,unknown_pairs=unknown,complete_pairs=complete,
                both_filled=filled,limit_no_fill=no_fill,limit_minus_open_filled_mean_pp=mean(filled_diff),
                limit_minus_open_complete_opportunity_mean_pp=mean(all_diff),
                limit_minus_open_unknown_minus100_sensitivity_pp=mean(stress),
                independent_or_causal_advantage_verified=False)

def run(source_dsn,writer_dsn,cache_dir):
    import psycopg
    from nova_paper_league_report import evaluate as paper_report,empty as empty_paper_report
    batches=[];persisted=[]
    with psycopg.connect(writer_dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='15s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_evolution_writer"):raise ValueError("READER_IDENTITY")
        for row in db.execute(f"SELECT entry_day,prepared_at,entry_open,digest,packed,stored_at FROM {TABLE} ORDER BY entry_day LIMIT 61"):
            batches.append((read_batch(row),row[-1]));persisted.append(row)
        if len(batches)>60:raise ValueError("BATCH_CAP")
    base=dict(independent_observation_verified=False,orders_enabled=False,signal_authorized=False,provider_calls=0,db_write=False)
    if not batches:return dict(base,state="NO_OBSERVATION_BATCHES",observed_batches=0,summary=summarize([]),regime_audit=regime_summary([],[]),paper_league=empty_paper_report())
    frames,old_days,chosen=load(source_dsn,cache_dir)
    for m in PANEL_SHA:verify_panel(m,chosen[m])
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='20s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("neondb","nova_atr_source_reader"):raise ValueError("SOURCE_IDENTITY")
        if db.execute("SELECT has_table_privilege(current_user,'nova_krx_daily_v1.daily','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()!=(False,):raise ValueError("SOURCE_WRITE_PRIVILEGE")
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        if any(t>now for _,t in batches):raise ValueError("CLOCK_SKEW")
        ds=list(reviewed_sessions(FIRST,now.date()));f.days_checked(ds)
        pub=latest_published(now,ds)
        if pub is None:raise ValueError("PUBLICATION")
        if old_days!=[x.strftime("%Y%m%d") for x in ds if x<=BASE]:raise ValueError("HISTORY_CALENDAR")
        days=[x.strftime("%Y%m%d") for x in ds if BASE<x<=pub]
        if len(days)>150:raise ValueError("OUTCOME_HISTORY_CAP")
        prior=dict(d.BASE_COUNTS);hashes=[];times={};parts={m:[] for m in PANEL_SHA}
        for day in days:
            row=db.execute("SELECT day,body,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily WHERE day=%s",(day,)).fetchone()
            if row is None:raise ValueError("MISSING_ARCHIVE_DAY")
            data,prior,h=unpack(row,day,prior,now);hashes.append([day,h]);times[day]=row[-1]
            for m in PANEL_SHA:parts[m].append(data[m][data[m].code.isin(chosen[m])])
        frames={m:pd.concat([frames[m],*parts[m]],ignore_index=True) for m in PANEL_SHA}
    rows=[]
    for q,stored in batches:rows.extend(replay(q,frames,ds,now,hashes,times,stored))
    return dict(base,state="EVOLUTION_OUTCOME_READ_ONLY",asof=pub.isoformat(),observed_batches=len(batches),
                covered_stock_slots=sum(len(v["receipts"]) for q,_ in batches for v in q["reports"].values()),
                unavailable_stock_slots=sum(len(v["unavailable"]) for q,_ in batches for v in q["reports"].values()),summary=summarize(rows),regime_audit=regime_summary(rows,[q for q,_ in batches]),
                paper_league=paper_report(persisted,frames,ds,now,hashes,times))
