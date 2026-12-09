"""Research-only replay of actual NOVA completed-bar rule functions.
Not actual published recommendations, full production filters, or a portfolio.
Caller supplies source-verified continuous segments and prior-close index map.
"""
from collections import defaultdict
import numpy as np
import pandas as pd
from engine import Config, feature_frame, decide, WARMUP
from core_comparison import _core_at
from nova_candle_pattern_evolution import masks

HORIZON=5
FAMILIES=("baseline","five_core")
# Freeze previous research hypothesis: preceding FIVE bars, excluding signal day.
def warning(g):
    return masks(g)["bearish_harami"].shift(1,fill_value=False).rolling(5,min_periods=5).max().fillna(0).astype(bool)

def blank():
    return dict(events=0,resolved=0,unknown=0,positive=0,clean=0,adverse=0,stress_sum=0.)

def replay(g,market,stats,last):
    """Select baseline events BEFORE partition by warning. Never refill vetoed slots."""
    if len(g)<WARMUP+1:return
    if g.code.nunique()!=1 or not g.seq.diff().iloc[1:].eq(1).all() or not g.day.is_monotonic_increasing or g.day.duplicated().any():
        raise ValueError("CONTINUITY")
    data=g[["open","high","low","close","vol"]].rename(columns=dict(zip(("open","high","low","close","vol"),("Open","High","Low","Close","Volume"))))
    data.index=pd.to_datetime(g.day.to_numpy(),format="%Y%m%d")
    f=feature_frame(data,"스윙")
    if len(f)!=len(g) or not f.index.equals(data.index):raise ValueError("FEATURE_SCOPE")
    cfg=Config.for_mode("스윙")
    w=warning(g).to_numpy()
    for i in range(WARMUP-1,len(g)):
        d=decide(f,cfg,i)
        c=_core_at(f,i,market)
        selected={"baseline":d.signal=="BUY" and not d.risk_veto,"five_core":c["status"]=="READY" and c["signal"]=="BUY"}
        seq=int(g.seq.iloc[i]);code=str(g.code.iloc[i]);year=str(g.day.iloc[i])[:4]
        for family,active in selected.items():
            key=(family,code)
            if not active or seq<=last.get(key,-1):continue
            last[key]=seq+HORIZON
            groups=("all","warning" if w[i] else "retained")
            for group in groups:
                for period in ("all",year):
                    q=stats[(family,group,period)];q["events"]+=1
                    if i+HORIZON>=len(g):
                        q["unknown"]+=1;continue
                    entry=float(g.open.iloc[i+1]);exit_=float(g.close.iloc[i+HORIZON]);mae=float(g.low.iloc[i+1:i+HORIZON+1].min())/entry-1
                    stress=100*(exit_*.997/(entry*1.003)-1)
                    net=100*(exit_*.9985/(entry*1.0015)-1)
                    q["resolved"]+=1;q["positive"]+=int(stress>0);q["clean"]+=int(net>=3 and mae>-.05)
                    q["adverse"]+=int(mae<=-.05);q["stress_sum"]+=stress

def summary(stats):
    rows=[]
    for (family,group,period),q in sorted(stats.items()):
        n=q["resolved"];total=q["events"]
        if total!=n+q["unknown"]:raise ValueError("DENOMINATOR")
        rows.append(dict(family=family,group=group,period=period,**q,
            stress_mean_pct=q["stress_sum"]/n if n>=30 else None,
            stress_win_pct=100*q["positive"]/n if n>=30 else None,
            adverse_pct=100*q["adverse"]/n if n>=30 else None,
            unknown_minus100_sensitivity_pct=(q["stress_sum"]-100*q["unknown"])/total if total>=30 else None))
    for family,group,period in stats:
        if group!="all":continue
        q=stats[(family,group,period)]
        for k in ("events","resolved","unknown","positive","clean","adverse"):
            if q[k]!=stats.get((family,"warning",period),blank())[k]+stats.get((family,"retained",period),blank())[k]:raise ValueError("PARTITION")
    return rows

def audit(stock_zip,index_csv,panel_offset=100):
    import zipfile
    from nova_rebound_entry_research import STOCK_SHA,INDEX_SHA,MARKETS,COLS,NAMES,file_sha,panel,segments,require
    require(file_sha(stock_zip)==STOCK_SHA and file_sha(index_csv)==INDEX_SHA,"SOURCE_HASH")
    index=pd.read_csv(index_csv,dtype={"day":str})
    days=sorted(index.day.unique())
    require(len(days)==729 and days[0]=="20231127" and days[-1]=="20261125","CALENDAR")
    require(not index.duplicated(["day","market"]).any() and set(index.market)==set(MARKETS),"INDEX_IDENTITY")
    report={}
    with zipfile.ZipFile(stock_zip) as z:
        for market in MARKETS:
            m=index[index.market.eq(market)].sort_values("day")
            require(m.day.tolist()==days and np.isfinite(m.close).all() and m.close.gt(0).all(),"INDEX_SCOPE")
            lookup=dict(zip(pd.to_datetime(m.day,format="%Y%m%d").dt.strftime("%Y-%m-%d"),m.close))
            files=sorted(n for n in z.namelist() if n.startswith(market+"_") and n.endswith(".csv"))
            require(len(files)==4,"ARCHIVE_SCOPE")
            dtype={"BAS_DD":str,"ISU_CD":str}
            first=pd.read_csv(z.open(files[0]),usecols=COLS,dtype=dtype)
            codes=panel(first.loc[first.BAS_DD.eq(days[0]),"ISU_CD"],100,panel_offset)
            require(len(codes)==100,"PANEL")
            frames=[];seen=set()
            for name in files:
                for chunk in pd.read_csv(z.open(name),usecols=COLS,dtype=dtype,chunksize=100000):
                    seen.update(chunk.BAS_DD.unique())
                    frames.append(chunk[chunk.ISU_CD.isin(codes)].rename(columns=dict(zip(COLS,NAMES))))
            require(sorted(seen)==days,"STOCK_CALENDAR")
            stats=defaultdict(blank);last={}
            for g in segments(pd.concat(frames,ignore_index=True),days):replay(g,lookup,stats,last)
            report[market]=dict(panel_symbols=len(codes),results=summary(stats))
    return dict(state="CORE_RULE_CANDLE_REPLAY_ONLY",markets=report,panel_offset=panel_offset,
        uses_engine_decide=True,uses_core_at=True,production_recommendation_parity=False,independent_holdout=False,
        historical_reuse=True,signal_authorized=False,orders_enabled=False,provider_calls=0,db_write=False)

if __name__=="__main__":
    import argparse,json
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stock-zip",required=True);p.add_argument("--index-csv",required=True)
    p.add_argument("--panel-offset",type=int,choices=(0,100),default=100)
    a=p.parse_args()
    print(json.dumps(audit(a.stock_zip,a.index_csv,a.panel_offset),allow_nan=False))
