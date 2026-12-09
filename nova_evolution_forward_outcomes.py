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

def replay(q,frames,sessions,now,hashes,times,stored):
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
        targets={x["code"]:x for x in report["receipts"] if x["arms"]}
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
            rows.extend(dict(entry_day=q["entry_day"],market=m,code=code,receipt_sha256=x["receipt_sha256"],**v) for v in rr)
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

def run(source_dsn,writer_dsn,cache_dir):
    import psycopg
    batches=[]
    with psycopg.connect(writer_dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='15s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_evolution_writer"):raise ValueError("READER_IDENTITY")
        for row in db.execute(f"SELECT entry_day,prepared_at,entry_open,digest,packed,stored_at FROM {TABLE} ORDER BY entry_day LIMIT 61"):
            batches.append((read_batch(row),row[-1]))
        if len(batches)>60:raise ValueError("BATCH_CAP")
    base=dict(independent_observation_verified=False,orders_enabled=False,signal_authorized=False,provider_calls=0,db_write=False)
    if not batches:return dict(base,state="NO_OBSERVATION_BATCHES",observed_batches=0,summary=summarize([]))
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
                unavailable_stock_slots=sum(len(v["unavailable"]) for q,_ in batches for v in q["reports"].values()),summary=summarize(rows))
