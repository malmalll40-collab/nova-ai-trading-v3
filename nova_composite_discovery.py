"""Read-only 10-year fixed-panel composite discovery. No live use."""
import argparse, gzip, hashlib, json, zipfile
from pathlib import Path
from collections import defaultdict
import numpy as np
import pandas as pd
PINS='a3198915e5c66163e47846497e9ad15be9fca2083e8cf67ec64d62365d3d5e41 22794e29f4ad1051f205ff9c4ccf05869187cc8cc9d148a127e924f1801d9f2f 47fc2e57d58180f3e64ed3752d24e26145d0314c75239b318378a680de0c827d 9efbe074a08b8e22bc397d397967452dca7b9aa6db77e92829133138d098112a d8bb8e8f56047c0c349768eaf1341d0dec55a9d3848096a5d267cc9d52f66c10 f5b73676435581d1ee6499f9e65928e5d2682632a4a0a56459b640f8546a5f94 43b1d0b10f5695b23be653a15c11eca5c26fe86d31ad24d51af34c4809465c1a 367ad0fcb029a6cdfa5f54170d6654971286f9362725a076b5813cb717dad993'.split()
RECENT='b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753'
COLS='BAS_DD ISU_CD TDD_CLSPRC CMPPREVDD_PRC TDD_OPNPRC TDD_HGPRC TDD_LWPRC ACC_TRDVOL ACC_TRDVAL LIST_SHRS MKTCAP'.split()
NAMES='day code close delta open high low vol turnover shares cap'.split()
MARKETS=('KOSPI','KOSDAQ')
FEATURES='mid highpos strength volume compress wick floor reclaim'.split()
def need(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(root,recent):
    rows=defaultdict(list);days=defaultdict(set);panel={};count=0
    for y,pin in zip(range(2016,2024),PINS):
        p=Path(root)/f'NOVA_KRX_{y}.zip';need(sha(p)==pin,'archive hash')
        with zipfile.ZipFile(p) as z:
            man=json.loads(z.read('manifest.json'));need(not man['missing_requests'] and len(man['items'])==man['expected_requests'],'manifest')
            for x in sorted(man['items'],key=lambda x:(x['day'],x['service'])):
                m,d=x['service'],x['day']
                if m not in MARKETS:continue
                blob=z.read(x['file']);need(hashlib.sha256(blob).hexdigest()==x['sha256'],'member hash');a=json.loads(gzip.decompress(blob));rr=a['OutBlock_1'];need(a['day']==d and a['service']==m and len(rr)==x['rows'],'identity')
                if not rr:continue
                ids=[r['ISU_CD'] for r in rr];need(len(set(ids))==len(ids) and all(r['BAS_DD']==d and r['MKT_NM']==m for r in rr),'row identity');need(d not in days[m],'duplicate day');days[m].add(d);count+=len(rr)
                if m not in panel:
                    need(d=='20161128','panel date');panel[m]=set(sorted(ids,key=lambda s:(hashlib.sha256(('NOVA_REBOUND_FIXED_V1:'+s).encode()).hexdigest(),s))[:100]);need(len(panel[m])==100,'panel')
                rows[m].extend(tuple(r[k] for k in COLS) for r in rr if r['ISU_CD'] in panel[m])
        print('loaded',y,flush=True)
    need(count==4030915 and days['KOSPI']==days['KOSDAQ'] and len(days['KOSPI'])==1721,'old scope')
    need(sha(recent)==RECENT,'recent hash');n=0;newdays=defaultdict(set)
    with zipfile.ZipFile(recent) as z:
        for m in MARKETS:
            for y in range(2023,2027):
                with z.open(f'{m}_{y}.csv') as f:a=pd.read_csv(f,dtype={'ISU_CD':str,'BAS_DD':str},usecols=COLS+['MKT_NM'])
                need(a.MKT_NM.eq(m).all() and a.BAS_DD.str.startswith(str(y)).all() and not a.duplicated(['BAS_DD','ISU_CD']).any(),'recent identity');ds=set(a.BAS_DD);need(not ds&newdays[m],'recent duplicate');newdays[m]|=ds;n+=len(a);rows[m].extend(a.loc[a.ISU_CD.isin(panel[m]),COLS].itertuples(index=False,name=None))
    need(n==1995617 and newdays['KOSPI']==newdays['KOSDAQ'] and len(newdays['KOSPI'])==729,'recent scope');cal=sorted(days['KOSPI']|newdays['KOSPI']);need(len(cal)==2450 and cal[0]=='20161128' and cal[-1]=='20261125','calendar');return cal,{m:pd.DataFrame(rows[m],columns=NAMES) for m in MARKETS}
def segments(f,cal):
    f=f.sort_values(['code','day']).copy();need(not f.duplicated(['code','day']).any() and f.day.isin(cal).all(),'identity');f['seq']=f.day.map(dict(zip(cal,range(len(cal)))))
    for k in NAMES[2:]:f[k]=pd.to_numeric(f[k].astype(str).str.replace(',','',regex=False),errors='coerce')
    valid=np.isfinite(f[NAMES[2:]]).all(axis=1)&f[['open','high','low','close','vol','shares']].gt(0).all(axis=1)&(f.low<=f[['open','close']].min(axis=1))&(f.high>=f[['open','close']].max(axis=1))&(f.cap==f.close*f.shares)
    boundary=(f.code!=f.code.shift())|(f.seq.diff()!=1)|(f.close-f.delta!=f.close.shift())|(f.shares!=f.shares.shift())|~valid|~valid.shift(fill_value=False)
    for _,g in f[valid].groupby(boundary.cumsum()[valid],sort=False):
        if len(g)>=120:yield g

def features(g):
    c,o,h,l,v,t=(g[k] for k in ('close','open','high','low','vol','turnover'));p=c.shift();atr=pd.concat([h-l,(h-p).abs(),(l-p).abs()],axis=1).max(axis=1).rolling(14).mean();ema=c.ewm(span=20,adjust=False).mean();lo=l.rolling(120).min();hi=h.rolling(120).max();pos=(c-lo)/(hi-lo).replace(0,np.nan);r=(h-l)/c
    g=g.copy();g['ret5']=(c/c.shift(5)-1).where(pos.notna());g['ret20']=(c/c.shift(20)-1).where(pos.notna());g['mid']=pos.between(.33,.67);g['highpos']=pos.ge(.8);g['volume']=(v/v.shift().rolling(20).mean()).ge(1.2);g['compress']=r.shift().rolling(5).mean().le(.8*r.shift(6).rolling(20).mean());g['wick']=((np.minimum(c,o)-l)/(h-l).replace(0,np.nan)).ge(.35)&(c>o);g['floor']=l.shift().rolling(5).min().gt(l.shift(6).rolling(15).min());g['reclaim']=(p<=ema.shift())&(c>ema)&(c>p);g['breakout']=c>h.shift().rolling(10).max();g['bull']=(c>o)&(c>p);g['safe']=pos.notna()&(atr/c).between(.003,.08)&(c<=ema+2.5*atr)&t.shift().rolling(20).median().ge(100_000_000)
    entry=o.shift(-1);exit=c.shift(-5);low=pd.concat([l.shift(-i) for i in range(1,6)],axis=1).min(axis=1,skipna=False);g['net']=100*(exit*.997/(entry*1.003)-1);g['stress']=100*(exit*.995/(entry*1.005)-1);g['mae']=100*(low/entry-1);return g

def masks(f):
    s,v,q=f.strength,f.volume,f.compress
    return {'strength_compression':s&q&v&f.breakout,'midrange_reclaim':f.mid&s&v&f.reclaim,'highrange_volume':f.highpos&s&v&f.breakout,'floor_reversal':f.floor&f.wick&s&v,'quiet_accumulation':q&f.floor&s&f.bull,'relative_turn':f.reclaim&s&f.wick}
def stats(f,mask):
    x=f[mask];k=x[x.known];n=len(k);u=int(x.unknown.sum());clean=int(k.clean.sum());base=int(f.clean.sum());return dict(signals=len(x),known=n,unknown=u,excluded=int(x.excluded.sum()),clean=clean,precision=100*clean/n if n else None,recall=100*clean/base if base else None,stress_mean=float(k.stress.mean()) if n else None,unknown_penalty=(float(k.stress.sum())-100*u)/(n+u) if n+u else None)
def evaluate(cal,frames):
    results=[];contrasts=[];coverage={}
    for m,raw in frames.items():
        f=pd.concat([features(g) for g in segments(raw,cal)],ignore_index=True);peer=f.groupby('day').ret5;f['strength']=peer.rank(pct=True).ge(.8)&peer.transform('count').ge(30);med=f.groupby('day').ret20.agg(['median','count']).reindex(cal).shift();reg=pd.Series(np.select([med['count'].lt(30)|med['median'].isna(),med['median'].gt(.03),med['median'].lt(-.03)],['U','A','D'],default='S'),index=cal)
        f['regime']=f.day.map(reg);f=f[f.safe&f.regime.ne('U')].copy();f['period']=np.where(f.day<='20231124','older','recent');end=f.seq.add(5).map(dict(enumerate(cal)));f['excluded']=end.isna()|end.str[:4].ne(f.day.str[:4])|((f.period=='older')&end.gt('20231124'));f['known']=~f.excluded&f.stress.notna()&f.mae.notna();f['unknown']=~f.excluded&~f.known;f['clean']=f.known&f.net.ge(3)&f.mae.gt(-5);coverage[m]=dict(eligible=len(f),known=int(f.known.sum()),unknown=int(f.unknown.sum()),excluded=int(f.excluded.sum()))
        for p in ('older','recent'):
            for regime in ('A','D','S','ALL'):
                x=f[(f.period==p)&((f.regime==regime) if regime!='ALL' else True)]
                for rule,mask in {'baseline':pd.Series(True,index=x.index),**masks(x)}.items():results.append(dict(market=m,period=p,regime=regime,rule=rule,**stats(x,mask)))
                k=x[x.known];w=k[k.clean];b=k[~k.clean]
                for key in FEATURES:
                    a=float(w[key].mean()*100) if len(w) else None;c=float(b[key].mean()*100) if len(b) else None;contrasts.append(dict(market=m,period=p,regime=regime,feature=key,clean_n=len(w),other_n=len(b),clean_feature_pct=a,other_feature_pct=c,delta_pp=a-c if a is not None and c is not None else None))
    return dict(state='EXPLORATORY_COMPOSITE_ONLY',sessions=len(cal),first=cal[0],last=cal[-1],panel_initial=200,coverage=coverage,results=results,contrasts=contrasts,regime='lagged fixed-cohort median 20-session return; not index',peer_rank='same-day fixed-cohort rank; not full market',independent_holdout=False,adjusted_prices_verified=False,portfolio_simulation=False,signal_authorized=False,orders_enabled=False)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('annual');p.add_argument('recent');p.add_argument('output');a=p.parse_args();d,f=load(a.annual,a.recent);r=evaluate(d,f);Path(a.output).write_text(json.dumps(r,allow_nan=False,indent=2));print('COMPLETE',r['coverage'])
