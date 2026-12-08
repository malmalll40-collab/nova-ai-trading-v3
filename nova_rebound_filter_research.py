"""Matched rebound filter study. No live selection or provider calls."""
import argparse,json,zipfile
import numpy as np
import pandas as pd
from nova_rebound_entry_research import (STOCK_SHA,INDEX_SHA,MARKETS,COLS,NAMES,
    WARMUP,HORIZON,file_sha,panel,segments,entry_condition,market_states,require)
from nova_regime_breakout_research import peer_context

METHODS=('base','rs','volume','both')

def features(g):
    g=g.copy();g['base']=entry_condition(g)
    g['ret20']=g.close/g.close.shift(20)-1
    g['vr']=g.vol/g.vol.shift().rolling(20).mean()
    g['ready']=np.arange(len(g))>=WARMUP-1
    g['net']=(g.close.shift(-HORIZON)*(1-.0015)/(g.open.shift(-1)*(1+.0015))-1)*100
    g['stress']=(g.close.shift(-HORIZON)*(1-.003)/(g.open.shift(-1)*(1+.003))-1)*100
    g['mae']=(pd.concat([g.low.shift(-i) for i in range(1,HORIZON+1)],axis=1).min(axis=1)/g.open.shift(-1)-1)*100
    return g

def compare(f,states):
    f=peer_context(f);f['state']=f.day.map(states)
    f=f[f.ready&f.net.notna()&f.peer_median.notna()&f.state.eq('R')].copy()
    f['rs']=f['base']&(f.ret20>f.peer_median)
    f['volume']=f['base']&(f.vr>=1.2);f['both']=f['rs']&f['volume']
    out={}
    for k in METHODS:
        s=f[f[k]];entries=[]
        for _,g in s.groupby('seg'):
            last=-1
            for row in g.sort_values('seq').itertuples():
                if row.seq>last:entries.append(row);last=row.seq+HORIZON
        n=len(entries)
        out[k]=dict(signals=len(s),captured=int(((s.net>=3)&(s.mae>-5)).sum()),
            entries=n,mean=round(float(np.mean([r.net for r in entries])),4) if n else None,
            stress=round(float(np.mean([r.stress for r in entries])),4) if n else None,
            adverse=sum(r.mae<=-5 for r in entries),wins=sum(r.net>0 for r in entries))
    require(all(out[k]['signals']<=out['base']['signals'] and out[k]['captured']<=out['base']['captured'] for k in METHODS),'SUBSET')
    return dict(eligible=len(f),clean=int(((f.net>=3)&(f.mae>-5)).sum()),methods=out)

def audit(stock_zip,index_csv):
    require(file_sha(stock_zip)==STOCK_SHA and file_sha(index_csv)==INDEX_SHA,'SOURCE_HASH')
    index=pd.read_csv(index_csv,dtype={'day':str});days=sorted(index.day.unique())
    require(len(days)==729 and days[0]=='20231127' and days[-1]=='20261125','CALENDAR')
    states=market_states(index,days);report={}
    with zipfile.ZipFile(stock_zip) as z:
        for m in MARKETS:
            files=sorted(n for n in z.namelist() if n.startswith(m+'_') and n.endswith('.csv'))
            require(len(files)==4,'ARCHIVE_SCOPE')
            dtype={'BAS_DD':str,'ISU_CD':str}
            first=pd.read_csv(z.open(files[0]),usecols=COLS,dtype=dtype)
            codes=first.loc[first.BAS_DD.eq(days[0]),'ISU_CD']
            panels={'first':set(panel(codes,100)), 'second':set(panel(codes,100,100))}
            require(all(len(v)==100 for v in panels.values()) and not panels['first']&panels['second'],'PANEL')
            wanted=panels['first']|panels['second'];parts=[];seen=set()
            for name in files:
                for q in pd.read_csv(z.open(name),usecols=COLS,dtype=dtype,chunksize=100000):
                    seen.update(q.BAS_DD.unique())
                    parts.append(q[q.ISU_CD.isin(wanted)].rename(columns=dict(zip(COLS,NAMES))))
            require(sorted(seen)==days,'STOCK_CALENDAR')
            f=pd.concat(parts,ignore_index=True);report[m]={}
            for key,codes in panels.items():
                gs=[features(g) for g in segments(f[f.code.isin(codes)],days) if len(g)>=21]
                require(bool(gs),'NO_SEGMENTS')
                report[m][key]=compare(pd.concat(gs,ignore_index=True),states[m])
    return dict(state='REBOUND_FILTER_EXPLORATORY_ONLY',markets=report,peer_strength_is_panel_only=True,
        matched_opportunities=True,disjoint_stock_panels=True,independent_dates=False,independent_holdout=False,
        separate_nonoverlap_paths=True,thresholds_selected_after_review=True,signal_authorized=False,
        orders_enabled=False,provider_calls=0,db_write=False)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--stock-zip',required=True);p.add_argument('--index-csv',required=True)
    a=p.parse_args();print(json.dumps(audit(a.stock_zip,a.index_csv),allow_nan=False))
