"""Read-only D1–D3 outcome replay from stored pre-open batches."""
from collections import Counter,defaultdict
import math
import pandas as pd
from krx_publication import local,latest_published
from nova_atr_reviewed_calendar import reviewed_sessions
import nova_atr_forward_source as src
import nova_atr_reversal_research as a
import nova_atr_down_forward_contract as d
import nova_atr_down_store as store

def settle(x,frame,days):
    signal=x["signal_day"];entry=x["expected_entry_day"]
    if entry not in days:
        return dict(state="AWAITING_PUBLISHED_ENTRY")
    if signal not in days or days.index(entry)!=days.index(signal)+1:
        raise ValueError("SESSION_ORDER")
    for g in a.segments(frame,days) if not frame.empty else ():
        dates=list(g.day)
        if entry not in dates:
            continue
        e=dates.index(entry)
        if e==0 or dates[e-1]!=signal:
            break
        price=float(g.open.iloc[e])
        if not x["new_stop"]<price<x["target"]:
            return dict(state="CANCEL_GAP")
        result=a.outcome(g[["open","high","low","close","vol"]].to_numpy(float),e,price,x["new_stop"],x["target"])
        if result is not None:
            ratio,state,_=result
            return dict(state=state,net_pct=100*(ratio*(1-.0015)/(1+.0015)-1),
                        stress_pct=100*(ratio*(1-.003)/(1+.003)-1))
        break
    return dict(state="UNRESOLVED_MATURE" if days.index(days[-1])-days.index(entry)>=a.HOLD-1 else "PENDING_OR_DATA_BREAK")

def replay(q,frames,days,hashes,times,stored):
    store.validate(q)
    source=[x for x in hashes if x[0]<=q["asof"].replace("-","")]
    if source!=q["source_days"] or any(times[day]>stored for day,_ in source):
        raise ValueError("SOURCE_REVISION_OR_LATE")
    rows=[]
    for m,r in q["reports"].items():
        for x in r["rows"]:
            g=frames[m];g=g[(g.code==x["code"])&(g.day>=x["signal_day"])]
            rows.append(dict(id=x["id"],market=m,rule=x["rule"],code=x["code"],
                             receipt_sha256=x["receipt_sha256"],**settle(x,g,days)))
    return rows

def summarize(rows):
    ids=[x["id"] for x in rows]
    if len(ids)!=len(set(ids)) or any(x["rule"] not in d.RULES for x in rows):
        raise ValueError("CANDIDATE_IDENTITY")
    out={}
    for rule in d.RULES:
        q=[x for x in rows if x["rule"]==rule];counts=Counter(x["state"] for x in q)
        done=[x for x in q if x["state"] in ("STOP","TARGET","TIME")]
        n=len(done);u=counts["UNRESOLVED_MATURE"]
        if any(not math.isfinite(x[k]) for x in done for k in ("stress_pct","net_pct")):
            raise ValueError("OUTCOME_NUMBER")
        total=sum(x["stress_pct"] for x in done)
        out[rule]=dict(observed=len(q),states=dict(counts),resolved=n,unresolved_mature=u,
                       mean_stress_pct=total/n if n else None,
                       win_pct=100*sum(x["net_pct"]>0 for x in done)/n if n else None,
                       worst_net_pct=min((x["net_pct"] for x in done),default=None),
                       unknown_minus100_sensitivity_pct=(total-100*u)/(n+u) if n+u else None)
    return out

def run(source_dsn,writer_dsn):
    import psycopg
    batches=[]
    with psycopg.connect(writer_dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='15s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_atr_writer"):
            raise ValueError("READER_IDENTITY")
        for row in db.execute(f"SELECT entry_day,prepared_at,entry_open,digest,packed,stored_at FROM {store.TABLE} ORDER BY entry_day LIMIT 121"):
            batches.append((store.read_batch(row),row[-1]))
        if len(batches)>120:
            raise ValueError("BATCH_CAP")
    if not batches:
        return dict(state="NO_OBSERVATION_BATCHES",observed_batches=0,summary=summarize([]),
                    signal_authorized=False,orders_enabled=False,independent_observation_verified=False,provider_calls=0)
    codes={m:{x["code"] for q,_ in batches for x in q["reports"][m]["rows"]} for m in ("KOSPI","KOSDAQ")}
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='20s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("neondb","nova_atr_source_reader"):
            raise ValueError("SOURCE_IDENTITY")
        if db.execute("SELECT has_table_privilege(current_user,'nova_krx_daily_v1.daily','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()!=(False,):
            raise ValueError("SOURCE_WRITE_PRIVILEGE")
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        if any(stored>now for _,stored in batches):
            raise ValueError("CLOCK_SKEW")
        sessions=list(reviewed_sessions(src.BASE,now.date()))
        pub=latest_published(now,sessions)
        if pub is None:
            raise ValueError("NO_PUBLISHED_DAY")
        days=[v.strftime("%Y%m%d") for v in sessions if src.BASE<v<=pub]
        if len(days)>150:
            raise ValueError("OUTCOME_HISTORY_CAP")
        prior=dict(src.d.BASE_COUNTS);hashes=[];times={};parts={m:[] for m in codes}
        for day in days:
            row=db.execute("SELECT day,body,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily WHERE day=%s",(day,)).fetchone()
            if row is None:
                raise ValueError("MISSING_ARCHIVE_DAY")
            data,prior,h=src.unpack(row,day,prior,now)
            hashes.append([day,h]);times[day]=row[-1]
            for m in codes:
                parts[m].append(data[m][data[m].code.isin(codes[m])])
    frames={m:pd.concat(v,ignore_index=True) if v else pd.DataFrame(columns=a.NAMES) for m,v in parts.items()}
    rows=[]
    for q,stored in batches:
        rows.extend(replay(q,frames,days,hashes,times,stored))
    return dict(state="DOWN_ATR_OUTCOME_READ_ONLY",asof=pub.isoformat(),observed_batches=len(batches),
                complete_panel_batches=sum(all(r["complete_panel_review"] for r in q["reports"].values()) for q,_ in batches),
                summary=summarize(rows),rows=rows,signal_authorized=False,orders_enabled=False,
                independent_observation_verified=False,provider_calls=0)
