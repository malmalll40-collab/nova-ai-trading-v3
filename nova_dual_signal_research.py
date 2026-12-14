"""Offline candidate / failure-veto comparison; no trading integration."""
import argparse,json
from pathlib import Path
import numpy as np
import pandas as pd
import nova_composite_discovery as cd
POLICY={'version':'DUAL_SIGNAL_V1','risk_thresholds':{'extension_atr':1.5,'down_up_volume_ratio':1.2,'range_expansion_ratio':1.5},'cost_bps_per_side':30,'stress_bps_per_side':50,'hold_sessions':5,'risk_votes':[1,2],'historical_reuse':True}
def risk_features(g):
    f=cd.features(g)
    c,h,l,v=(g[k].astype(float) for k in ('close','high','low','vol'))
    prev=c.shift(); tr=pd.concat([h-l,(h-prev).abs(),(l-prev).abs()],axis=1).max(axis=1)
    atr=tr.rolling(14).mean();ema=c.ewm(span=20,adjust=False).mean()
    up=c.diff().gt(0).shift(1,fill_value=False);down=c.diff().lt(0).shift(1,fill_value=False)
    upn=up.rolling(10).sum();downn=down.rolling(10).sum();vp=v.shift()
    upv=vp.where(up,0).rolling(10).sum()/upn.replace(0,np.nan)
    downv=vp.where(down,0).rolling(10).sum()/downn.replace(0,np.nan)
    r=(h-l)/c
    expansion=r.shift().rolling(5).mean()/r.shift(6).rolling(20).mean().replace(0,np.nan)
    extension=(c-ema)/atr.replace(0,np.nan)
    f['risk_extension']=extension.gt(1.5)
    f['risk_pressure']=(upn>=2)&(downn>=2)&(downv>=1.2*upv)&upv.gt(0)
    f['risk_expansion']=expansion.ge(1.5)
    f['risk_ready']=extension.notna()&expansion.notna()&upn.notna()&downn.notna()&((upn<2)|(downn<2)|(upv.notna()&downv.notna()&upv.gt(0)))
    return f
RISK=['risk_extension','risk_pressure','risk_expansion']
def summarize(f,mask):
    q=cd.stats(f,mask);x=f.loc[mask&f.known];n=len(x)
    q.update(loss_pct=float(x.stress.lt(0).mean()*100) if n else None,adverse5_pct=float(x.mae.le(-5).mean()*100) if n else None,equal_day_stress_pct=float(x.groupby('day').stress.mean().mean()) if n else None)
    return q
def compare(f,parent):
    votes=f[RISK].sum(axis=1);ready=parent&f.risk_ready
    result={'parent':summarize(f,parent),'risk_unavailable':summarize(f,parent&~f.risk_ready)}
    for n in (1,2):
        keep=ready&(votes<n);reject=ready&(votes>=n)
        a,b=summarize(f,keep),summarize(f,reject);p=result['parent']
        cd.need(a['signals']+b['signals']+result['risk_unavailable']['signals']==p['signals'],'PARTITION')
        result[f'veto{n}']={'kept':a,'rejected':b,'clean_retention_pct':100*a['clean']/p['clean'] if p['clean'] else None}
    return result
def opportunities(cal,raw):
    f=pd.concat([risk_features(g) for g in cd.segments(raw,cal)],ignore_index=True)
    peer=f.groupby('day').ret5;f['strength']=peer.rank(pct=True).ge(.8)&peer.transform('count').ge(30)
    med=f.groupby('day').ret20.agg(['median','count']).reindex(cal).shift();reg=pd.Series(np.select([med['count'].lt(30)|med['median'].isna(),med['median'].gt(.03),med['median'].lt(-.03)],['U','A','D'],default='S'),index=cal)
    f['regime']=f.day.map(reg);f=f[f.safe&f.regime.ne('U')].copy();f['period']=np.where(f.day<='20231124','older','recent')
    end=f.seq.add(5).map(dict(enumerate(cal)));f['excluded']=end.isna()|end.str[:4].ne(f.day.str[:4])|((f.period=='older')&end.gt('20231124'))
    f['known']=~f.excluded&f.stress.notna()&f.mae.notna()&f.net.notna();f['unknown']=~f.excluded&~f.known;f['clean']=f.known&f.net.ge(3)&f.mae.gt(-5)
    return f

def evaluate(cal,frames):
    out=[];coverage={}
    for m,raw in frames.items():
        f=opportunities(cal,raw)
        coverage[m]=dict(eligible=len(f),known=int(f.known.sum()),unknown=int(f.unknown.sum()),excluded=int(f.excluded.sum()))
        for period in ('older','recent','ALL'):
            for regime in ('A','D','S','ALL'):
                x=f if period=='ALL' else f[f.period.eq(period)]
                if regime!='ALL':x=x[x.regime.eq(regime)]
                masks=cd.masks(x);masks['union']=pd.DataFrame(masks).any(axis=1)
                for rule,parent in masks.items():out.append(dict(market=m,period=period,regime=regime,rule=rule,**compare(x,parent)))
    return dict(state='DUAL_SIGNAL_RESEARCH_ONLY',policy=POLICY,sessions=len(cal),first=cal[0],last=cal[-1],panel_initial=200,coverage=coverage,results=out,regime='lagged fixed-cohort median; not official index',peer_rank='fixed-cohort',overlapping_opportunities=True,independent_holdout=False,adjusted_prices_verified=False,signal_authorized=False,orders_enabled=False,db_write=False)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('annual');p.add_argument('recent');p.add_argument('output');a=p.parse_args();days,frames=cd.load(a.annual,a.recent);q=evaluate(days,frames);Path(a.output).write_text(json.dumps(q,allow_nan=False,indent=2));print('COMPLETE',q['coverage'],flush=True)
