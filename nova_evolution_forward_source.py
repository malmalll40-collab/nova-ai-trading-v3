"""Verified KRX bridge for evolution research; explicit invocation only.
Reuses ATR source reader and cache without modifying ATR writer or scheduler.
"""
from datetime import datetime
import pandas as pd
from nova_atr_forward_source import observation_window,unpack,d,BASE
from nova_atr_history_cache import load
from nova_atr_down_index_source import read_seed,positive
from nova_evolution_forward_batch import prepare as batch
from nova_evolution_forward_contract import ANCHOR,POLICY
from krx_publication import local
MARKETS=("KOSPI","KOSDAQ")

def admit(window):
    now,ds,published,opening,days=window
    if ANCHOR not in ds or opening.date()<ANCHOR or (ds.index(opening.date())-ds.index(ANCHOR))%POLICY["step_sessions"]:raise ValueError("ANCHOR")
    if len(days)>120:raise ValueError("PILOT_HISTORY_CAP")
    return window

def prepare(source_dsn,cache_dir):
    import psycopg
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='10s'")
        _,_,_,_,required=admit(observation_window(db))
        found=[r[0] for r in db.execute("SELECT day FROM nova_krx_daily_v1.daily WHERE day=ANY(%s) ORDER BY day",(required,)).fetchall()]
        if found!=required:raise ValueError("MISSING_ARCHIVE_DAY")
    frames,old_days,chosen=load(source_dsn,cache_dir)
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='20s'")
        now,ds,published,opening,days=admit(observation_window(db))
        if days!=required or old_days!=[x.strftime("%Y%m%d") for x in ds if x<=BASE]:raise ValueError("SOURCE_CALENDAR_CHANGED")
        idx=read_seed(db,old_days);prior=dict(d.BASE_COUNTS);proofs=[]
        for day in days:
            row=db.execute("SELECT day,body,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily WHERE day=%s",(day,)).fetchone()
            if row is None:raise ValueError("MISSING_ARCHIVE_DAY")
            parts,prior,h=unpack(row,day,prior,now)
            closes=row[4].get("index_close")
            if not isinstance(closes,dict) or set(closes)!=set(MARKETS):raise ValueError("INDEX_CLOSES")
            for m in MARKETS:
                if day in idx[m]:raise ValueError("INDEX_REWRITE")
                idx[m][day]=positive(closes[m])
                frames[m]=pd.concat([frames[m],parts[m][parts[m].code.isin(chosen[m])]],ignore_index=True)
            proofs.append([day,h])
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        if now>=opening:raise ValueError("LATE")
        return batch(frames,idx,ds,now,opening,chosen,proofs)
