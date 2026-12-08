"""Local read-only exploratory rebound regime replay. Not production ATR parity.
Use only the fixed entry branch (not the relative strength OR branch), fixed
first-session panel, prior-session market state and separate entry paths.
No broker access, DB writes, live adoption or independent holdout claim.
"""
import argparse,hashlib,json,zipfile
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd

STOCK_SHA='b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753'
INDEX_SHA='65f04eed245d764cde4cbf8ac42e1a6b775ee6895dffdc80f873b459f0b1af81'
MARKETS=('KOSPI','KOSDAQ')
COLS=['BAS_DD','ISU_CD','TDD_CLSPRC','CMPPREVDD_PRC','TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','ACC_TRDVOL','ACC_TRDVAL','LIST_SHRS','MKTCAP']
NAMES=['day','code','close','delta','open','high','low','vol','turnover','shares','cap']
METHODS=('baseline','rebound','combined')
HORIZON=5
WARMUP=145

def require(ok,code):
    if not ok:raise ValueError(code)

def file_sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def market_states(index,days):
    require(days==sorted(set(days)) and not index.duplicated(['day','market']).any()
            and set(index.market)==set(MARKETS),'INDEX_SCOPE')
    out={}
    for market in MARKETS:
        p=index[index.market.eq(market)].set_index('day').sort_index().close
        require(list(p.index)==days and np.isfinite(p).all() and p.gt(0).all(),'INDEX_HISTORY')
        # Shift before the current decision: no current or future index data.
        p=p.shift(1)
        ma20=p.rolling(20).mean();ma50=p.rolling(50).mean()
        r20=p/p.shift(20)-1;vol=p.pct_change(fill_method=None).rolling(20).std(ddof=0)
        ready=ma50.notna()&r20.notna()&vol.notna()
        common=ready&(p>ma20)&(r20>=0)&(vol<=.04)
        states=np.where(~ready,'U',np.where(common,np.where(ma20>ma50,'B','R'),'X'))
        out[market]=dict(zip(days,states.tolist()))
    return out

def panel(codes,size=30,offset=0):
    require(type(size) is int and size in (30,100),'PANEL_SIZE')
    require(type(offset) is int and (offset==0 or (offset==100 and size==100)),'PANEL_OFFSET')
    return sorted(set(codes),key=lambda s:(hashlib.sha256(('NOVA_REBOUND_FIXED_V1:'+s).encode()).hexdigest(),s))[offset:offset+size]

def segments(frame,days):
    f=frame.sort_values(['code','day']).copy()
    require(not f.duplicated(['code','day']).any() and f.day.isin(days).all(),'STOCK_IDENTITY')
    f['seq']=f.day.map(dict(zip(days,range(len(days)))))
    for col in NAMES[2:]:f[col]=pd.to_numeric(f[col],errors='coerce')
    valid=np.isfinite(f[NAMES[2:]]).all(axis=1)&(f.close>0)&(f.open>0)&(f.low>0)&(f.low<=f[['open','close']].min(axis=1))&(f.high>=f[['open','close']].max(axis=1))&(f.vol>0)&(f.shares>0)&(f.cap==f.close*f.shares)
    boundary=(f.code!=f.code.shift())|(f.seq.diff()!=1)|(f.close-f.delta!=f.close.shift())|(f.shares!=f.shares.shift())|~valid|~valid.shift(fill_value=False)
    f['seg']=boundary.cumsum()
    for _,g in f[valid].groupby('seg',sort=False):yield g.reset_index(drop=True)

def entry_condition(g):
    c=g.close;prev=c.shift()
    tr=pd.concat([g.high-g.low,(g.high-prev).abs(),(g.low-prev).abs()],axis=1).max(axis=1)
    atr=tr.rolling(14).mean();e20=c.ewm(span=20,adjust=False).mean();e50=c.ewm(span=50,adjust=False).mean()
    vr=g.vol/g.vol.shift().rolling(20).mean();ph=g.high.shift().rolling(20).max()
    trend=(c>e20)&(e20>e50)&(e50>e50.shift(5))
    entry=((c>ph)&(vr>=1.1))|((g.low<=e20+.45*atr)&(c>=e20)&(c>prev)&(vr>=.85))
    risk=(atr/c).between(.003,.04)&(c<=e20+2.5*atr)
    return (trend&entry&risk).fillna(False).to_numpy()

def empty():
    return dict(eligible=0,clean_opportunities=0,signals=0,captured=0,entries=0,wins=0,adverse=0,clean=0,net_sum=0.,stress_sum=0.)

def replay_segment(g,states,stats,used,*,observe=None):
    if len(g)<WARMUP+HORIZON:return
    condition=entry_condition(g);last={k:-1 for k in METHODS}
    for i in range(WARMUP-1,len(g)-HORIZON):
        day=g.day.iloc[i];state=states[day]
        require(state in ('U','B','R','X'),'STATE')
        if state=='U':continue
        used.add(g.code.iloc[i])
        op=float(g.open.iloc[i+1]);exit=float(g.close.iloc[i+HORIZON])
        mae=(float(g.low.iloc[i+1:i+HORIZON+1].min())/op-1)*100
        net=(exit*(1-.0015)/(op*(1+.0015))-1)*100
        stress=(exit*(1-.003)/(op*(1+.003))-1)*100
        clean=net>=3 and mae>-5
        for method,allowed in zip(METHODS,(state=='B',state=='R',state in ('B','R'))):
            selected=bool(condition[i] and allowed)
            rows=[stats[(method,'all')],stats[(method,day[:4])]]
            for q in rows:
                q['eligible']+=1;q['clean_opportunities']+=int(clean);q['signals']+=int(selected);q['captured']+=int(selected and clean)
            if selected and i>last[method]:
                last[method]=i+HORIZON
                if observe is not None:
                    observe(method,day,g.code.iloc[i],net,stress,mae)
                for q in rows:
                    q['entries']+=1;q['wins']+=int(net>0);q['adverse']+=int(mae<=-5);q['clean']+=int(clean)
                    q['net_sum']+=net;q['stress_sum']+=stress

def summarize(q):
    n=q['entries'];return dict(q,mean_net_pct=q['net_sum']/n if n else None,
        mean_stress_pct=q['stress_sum']/n if n else None,hit_pct=100*q['wins']/n if n else None,
        adverse_pct=100*q['adverse']/n if n else None)

def audit(stock_zip,index_csv,*,panel_size=30,panel_offset=0):
    require(file_sha(stock_zip)==STOCK_SHA and file_sha(index_csv)==INDEX_SHA,'SOURCE_HASH')
    index=pd.read_csv(index_csv,dtype={'day':str});days=sorted(index.day.unique())
    require(len(days)==729 and days[0]=='20231127' and days[-1]=='20261125','CALENDAR')
    from nova_rebound_stability import StabilityAudit
    states=market_states(index,days);reports={};totals=defaultdict(empty)
    audit=StabilityAudit(days)
    with zipfile.ZipFile(stock_zip) as z:
        for market in MARKETS:
            files=sorted(n for n in z.namelist() if n.startswith(market+'_') and n.endswith('.csv'))
            require(len(files)==4,'ARCHIVE_SCOPE')
            dtype={'BAS_DD':str,'ISU_CD':str}
            first=pd.read_csv(z.open(files[0]),usecols=COLS,dtype=dtype)
            codes=panel(first.loc[first.BAS_DD.eq(days[0]),'ISU_CD'],panel_size,panel_offset)
            require(len(codes)==panel_size,'PANEL')
            frames=[];seen=set()
            for name in files:
                for q in pd.read_csv(z.open(name),usecols=COLS,dtype=dtype,chunksize=150000):
                    seen.update(q.BAS_DD.unique())
                    frames.append(q[q.ISU_CD.isin(codes)].rename(columns=dict(zip(COLS,NAMES))))
            require(sorted(seen)==days,'STOCK_CALENDAR')
            f=pd.concat(frames,ignore_index=True);stats=defaultdict(empty);used=set()
            for g in segments(f,days):replay_segment(g,states[market],stats,used,observe=audit.observer(market))
            b,r,c=[stats[(k,'all')] for k in METHODS]
            require(b['eligible']==r['eligible']==c['eligible'] and b['signals']+r['signals']==c['signals'] and b['captured']+r['captured']==c['captured'],'MATCHED_OPPORTUNITIES')
            for key,q in stats.items():
                for metric,value in q.items():totals[key][metric]+=value
            reports[market]=dict(panel_symbols=len(codes),eligible_symbols=len(used),raw_rows=len(f),results={m+'_'+y:summarize(q) for (m,y),q in stats.items()})
    return dict(state='EXPLORATORY_REBOUND_ENTRY_ONLY',first_day=days[0],last_day=days[-1],sessions=len(days),
        markets=reports,panel_size_per_market=panel_size,panel_offset=panel_offset,disjoint_from_first_100=panel_offset==100,stability=audit.report(reports),combined_markets={m+'_'+y:summarize(q) for (m,y),q in totals.items()},
        research_only=True,production_parity=False,independent_holdout=False,thresholds_selected_after_prior_review=True,
        signal_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--stock-zip',required=True);p.add_argument('--index-csv',required=True)
    p.add_argument('--panel-size',type=int,choices=(30,100),default=30)
    p.add_argument('--panel-offset',type=int,choices=(0,100),default=0)
    a=p.parse_args();print(json.dumps(audit(a.stock_zip,a.index_csv,panel_size=a.panel_size,panel_offset=a.panel_offset),allow_nan=False))
