"""Read-only D1–D3 pre-open preparation, separate from the parent ATR policy.
No persistence, order path, external provider calls, scheduling or activation.
"""
from datetime import datetime
from pathlib import Path
import tempfile
import pandas as pd
from krx_publication import local,latest_published
import nova_atr_forward_contract as base
import nova_atr_forward_source as src
import nova_atr_down_forward_contract as down
import nova_atr_down_index_source as ix
import nova_atr_reversal_research as a

def observe(frame,sessions,now,opening,market,codes,index,source_days):
    now=local(now);opening=local(opening)
    ds=list(sessions)
    base.verify_panel(market,codes)
    if ds!=sorted(set(ds)) or now.date()!=opening.date() or now>=opening:
        raise ValueError("OBSERVATION_WINDOW")
    pub=latest_published(now,ds)
    if pub is None or pub<base.FIRST_ANCHOR or base.FIRST_ANCHOR not in ds:
        raise ValueError("ANCHOR_NOT_READY")
    pos=ds.index(pub)
    if pos+1>=len(ds) or ds[pos+1]!=opening.date():
        raise ValueError("ENTRY_SESSION")
    days=[d.strftime("%Y%m%d") for d in ds[:pos+2]]
    closed=days[:-1];entry=days[-1]
    expected=[d.strftime("%Y%m%d") for d in ds[:pos+1] if d>src.BASE]
    if [x[0] for x in source_days]!=expected or any(len(x)!=2 or len(x[1])!=64 or any(k not in "0123456789abcdef" for k in x[1]) for x in source_days):
        raise ValueError("SOURCE_PREFIX")
    if set(index)!=set(ix.MARKETS) or any(set(index[m])!=set(closed) for m in ix.MARKETS):
        raise ValueError("INDEX_PREFIX")
    if not frame.empty and (not frame.day.isin(closed).all() or not frame.code.isin(codes).all()):
        raise ValueError("STOCK_SCOPE")
    source_sha=base.digest(dict(history=base.STOCK_SHA,index_seed=ix.SEED_SHA,days=source_days))
    covered=set();rows=[];origin=ds.index(base.FIRST_ANCHOR)
    if not frame.empty:
        for g in a.segments(frame,closed):
            if len(g)<a.WARMUP or g.day.iloc[-1]!=closed[-1]:
                continue
            code=str(g.code.iloc[0]);covered.add(code)
            for i in range(max(a.WARMUP-1,len(g)-20),len(g)):
                off=int(g.seq.iloc[i])-origin
                if off<0 or off%a.STEP:
                    continue
                for q in ix.evaluate(g,i,market,index,days,entry):
                    q.update(market=market,code=code,source_sha256=source_sha,
                             prepared_at=now.isoformat(),expected_entry_day=entry,
                             expected_open_at=opening.isoformat())
                    q["id"]=base.digest({k:q[k] for k in ("market","code","anchor","rule","policy_sha256")})
                    q["receipt_sha256"]=base.receipt_hash(q)
                    rows.append(q)
    if len({r["id"] for r in rows})!=len(rows):
        raise ValueError("DUPLICATE_CANDIDATE")
    return dict(state="DOWN_ATR_PREVIEW_ONLY",market=market,policy_sha256=down.POLICY_SHA,
                source_sha256=source_sha,asof=pub.isoformat(),expected_entry_day=entry,
                panel_count=400,eligible_history_count=len(covered),
                unverified_or_insufficient_count=400-len(covered),
                complete_panel_review=len(covered)==400,rows=rows,
                signal_authorized=False,orders_enabled=False,independent_observation_verified=False)

def prepare(source_dsn,root=None,*,cache_dir=None):
    """Explicit preview; source transaction is read-only. No evidence is written."""
    import psycopg
    if root is not None and cache_dir is not None:
        raise ValueError("HISTORY_MODE")
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='10s'")
        _,_,_,_,required=src.observation_window(db)
        found=[r[0] for r in db.execute("SELECT day FROM nova_krx_daily_v1.daily WHERE day=ANY(%s) ORDER BY day",(required,))]
        if found!=required:
            raise ValueError("MISSING_ARCHIVE_DAY")
    if cache_dir is not None:
        from nova_atr_history_cache import load
        frames,old_days,chosen=load(source_dsn,cache_dir)
    elif root is not None:
        frames,old_days,chosen=src.history(Path(root))
    else:
        from nova_atr_history_restore import restore
        with tempfile.TemporaryDirectory(prefix="nova-down-atr-") as tmp:
            frames,old_days,chosen=restore(source_dsn,Path(tmp))
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='20s'")
        now,sessions,pub,opening,required=src.observation_window(db)
        if old_days!=[x.strftime("%Y%m%d") for x in sessions if x<=src.BASE]:
            raise ValueError("HISTORY_CALENDAR_MISMATCH")
        index=ix.read_seed(db,old_days)
        prior=dict(src.d.BASE_COUNTS);hashes=[]
        for day in required:
            row=db.execute("SELECT day,body,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily WHERE day=%s",(day,)).fetchone()
            if row is None:
                raise ValueError("MISSING_ARCHIVE_DAY")
            parts,prior,h=src.unpack(row,day,prior,now)
            closes=row[4].get("index_close")
            if not isinstance(closes,dict) or set(closes)!=set(ix.MARKETS):
                raise ValueError("INDEX_CLOSES")
            for m in ix.MARKETS:
                if day in index[m]:
                    raise ValueError("INDEX_REWRITE")
                index[m][day]=ix.positive(closes[m])
                frames[m]=pd.concat([frames[m],parts[m][parts[m].code.isin(chosen[m])]],ignore_index=True)
            hashes.append([day,h])
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        reports={m:observe(frames[m],sessions,now,opening,m,chosen[m],index,hashes) for m in ix.MARKETS}
        finished=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        if finished>=opening or (finished-now).total_seconds()>120:
            raise ValueError("PREVIEW_LATE")
    return dict(state="DOWN_ATR_PREVIEW_ONLY",policy_sha256=down.POLICY_SHA,asof=pub.isoformat(),
                prepared_at=now.isoformat(),entry_open=opening.isoformat(),source_days=hashes,
                reports=reports,provider_calls=0,db_write=False,signal_authorized=False,
                orders_enabled=False,independent_observation_verified=False)
