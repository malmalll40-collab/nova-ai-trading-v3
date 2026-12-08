"""Fixed market-regime breakout comparison; exploratory, never live signals.
Reuses pinned 3-year input and price-continuity/panel helpers. The relative
strength comparator is the median of other valid panel stocks, not an index.
"""
import argparse,json,zipfile,hashlib
from collections import defaultdict
import numpy as np
import pandas as pd
from nova_rebound_entry_research import (STOCK_SHA,INDEX_SHA,MARKETS,COLS,NAMES,
                                        file_sha,panel,segments,require)
METHODS=('breakout','squeeze','peer_rs','combined')
REGIMES=('S','D','A','V')

def regimes(index,days):
    require(days==sorted(set(days)) and not index.duplicated(['day','market']).any()
            and set(index.market)==set(MARKETS),'INDEX_SCOPE')
    out={}
    for market in MARKETS:
        p=index[index.market.eq(market)].set_index('day').sort_index().close
        require(list(p.index)==days and np.isfinite(p).all() and p.gt(0).all(),'INDEX_HISTORY')
        p=p.shift(1)
        r=p/p.shift(20)-1;v=p.pct_change(fill_method=None).rolling(20).std(ddof=0)
        state=np.where(r.isna()|v.isna(),'U',np.where(v>.04,'V',np.where(r<-.03,'D',np.where(r>.03,'A','S'))))
        out[market]=dict(zip(days,state.tolist()))
    return out

def features(g):
    g=g.copy();c=g.close;v=g.vol;prev=c.shift()
    tr=pd.concat([g.high-g.low,(g.high-prev).abs(),(g.low-prev).abs()],axis=1).max(axis=1)
    atr=tr.ewm(alpha=1/20,adjust=False,min_periods=20).mean()
    mid=c.rolling(20).mean();sd=c.rolling(20).std(ddof=0);km=c.ewm(span=20,adjust=False,min_periods=20).mean()
    sq=(mid-2*sd>km-1.5*atr)&(mid+2*sd<km+1.5*atr)
    g['release']=sq.shift(1,fill_value=False)&~sq&(c>mid)&(c>prev)
    g['breakout']=(c>g.high.shift().rolling(20).max())&(v>=1.2*v.shift().rolling(20).mean())
    g['ret20']=c/c.shift(20)-1;g['ready']=np.arange(len(g))>=50
    g['net']=(c.shift(-5)*(1-.0015)/(g.open.shift(-1)*(1+.0015))-1)*100
    g['stress']=(c.shift(-5)*(1-.003)/(g.open.shift(-1)*(1+.003))-1)*100
    g['mae']=(pd.concat([g.low.shift(-i) for i in range(1,6)],axis=1).min(axis=1)/g.open.shift(-1)-1)*100
    return g

def peer_context(f):
    require(not f.duplicated(['day','code']).any(),'PEER_IDENTITY')
    f=f.copy();f['peer_median']=np.nan
    for _,g in f[f.ret20.notna()].groupby('day'):
        if len(g)<16:continue
        vals=g.ret20.to_numpy()
        f.loc[g.index,'peer_median']=[np.median(np.delete(vals,i)) for i in range(len(vals))]
    return f

def stats(entries):
    n=len(entries)
    return dict(entries=n,mean=float(np.mean([r.net for r in entries])) if n else None,
                stress=float(np.mean([r.stress for r in entries])) if n else None,
                wins=int(sum(r.net>0 for r in entries)),adverse=int(sum(r.mae<=-5 for r in entries)))

def sample_panel(codes,size=30):
    require(type(size) is int and size in (30,100),'PANEL_SIZE')
    return sorted(set(codes),key=lambda s:(hashlib.sha256(('NOVA_REBOUND_FIXED_V1:'+s).encode()).hexdigest(),s))[:size]

def concentration(entries):
    groups=defaultdict(list)
    for r in entries:groups[r.code].append(r.stress)
    n=len(entries);total=sum(r.stress for r in entries)
    deleted=[(total-sum(v))/(n-len(v)) for v in groups.values() if n>len(v)]
    return dict(unique_stocks=len(groups),largest_stock_share_pct=100*max(map(len,groups.values()))/n if n else None,
                worst_leave_one_stock_stress_pct=min(deleted) if deleted else None,
                sensitivity_only=True,confidence_interval=False)

def compare(f,states):
    f=peer_context(f);f['state']=f.day.map(states)
    f=f[f.ready&f.net.notna()&f.peer_median.notna()&f.state.isin(REGIMES)].copy()
    f['squeeze']=f.breakout&f.release;f['peer_rs']=f.breakout&(f.ret20>f.peer_median);f['combined']=f['squeeze']&f['peer_rs']
    result={}
    for regime in REGIMES:
        q=f[f.state.eq(regime)];clean=(q.net>=3)&(q.mae>-5)
        result[regime]=dict(opportunities=len(q),clean=int(clean.sum()),methods={})
        for method in METHODS:
            selected=q[q[method]];entries=[]
            # Separate paths for each regime/method, not a combined portfolio.
            for _,g in selected.groupby('seg'):
                last=-1
                for row in g.sort_values('seq').itertuples():
                    if row.seq>last:entries.append(row);last=row.seq+5
            result[regime]['methods'][method]=dict(stats(entries),concentration=concentration(entries),signals=len(selected),
                captured=int(((selected.net>=3)&(selected.mae>-5)).sum()),
                annual={y:stats([r for r in entries if r.day.startswith(y)]) for y in ('2024','2025','2026')})
    return dict(eligible_symbols=int(f.code.nunique()),eligible=len(f),results=result)

def audit(stock_zip,index_csv,*,panel_size=30):
    require(file_sha(stock_zip)==STOCK_SHA and file_sha(index_csv)==INDEX_SHA,'SOURCE_HASH')
    idx=pd.read_csv(index_csv,dtype={'day':str});days=sorted(idx.day.unique())
    require(len(days)==729 and days[0]=='20231127' and days[-1]=='20261125','CALENDAR')
    state=regimes(idx,days);report={}
    with zipfile.ZipFile(stock_zip) as z:
        for m in MARKETS:
            files=sorted(n for n in z.namelist() if n.startswith(m+'_') and n.endswith('.csv'))
            require(len(files)==4,'ARCHIVE_SCOPE')
            dtype={'BAS_DD':str,'ISU_CD':str}
            first=pd.read_csv(z.open(files[0]),usecols=COLS,dtype=dtype)
            codes=sample_panel(first.loc[first.BAS_DD.eq(days[0]),'ISU_CD'],panel_size)
            require(len(codes)==panel_size,'PANEL')
            frames=[];seen=set()
            for name in files:
                for q in pd.read_csv(z.open(name),usecols=COLS,dtype=dtype,chunksize=100000):
                    seen.update(q.BAS_DD.unique())
                    frames.append(q[q.ISU_CD.isin(codes)].rename(columns=dict(zip(COLS,NAMES))))
            require(sorted(seen)==days,'STOCK_CALENDAR')
            f=pd.concat(frames,ignore_index=True)
            parts=[features(g) for g in segments(f,days) if len(g)>=21]
            require(bool(parts),'NO_VALID_SEGMENTS')
            report[m]=dict(panel=len(codes),**compare(pd.concat(parts,ignore_index=True),state[m]))
    return dict(state='REGIME_BREAKOUT_EXPLORATORY_ONLY',markets=report,panel_size_per_market=panel_size,nested_panel_expansion=True,independent_holdout=False,
        peer_strength_is_panel_only=True,separate_regime_paths=True,production_parity=False,
        signal_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--stock-zip',required=True);p.add_argument('--index-csv',required=True)
    p.add_argument('--panel-size',type=int,choices=(30,100),default=30)
    a=p.parse_args();print(json.dumps(audit(a.stock_zip,a.index_csv,panel_size=a.panel_size),allow_nan=False))
