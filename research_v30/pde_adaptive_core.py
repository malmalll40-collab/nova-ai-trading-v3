"""Chronological core optimization; research only."""
import hashlib,pickle,sys
from pathlib import Path
import numpy as np,pandas as pd
try:
    from research_v30.pde_sequence import prepare,labels,net,FOLDS,H,SEQUENCE
except ModuleNotFoundError:
    from pde_sequence import prepare,labels,net,FOLDS,H,SEQUENCE
RULES=('core','strength','accelerating','persistent','confirmed','regime_strength','strength_veto','adaptive')
def candidates(p,rule):
    base=p.core;s=base&p.strength_gate
    masks={'core':base,'strength':s,'accelerating':s&p.relative20_d5_0.gt(0),'persistent':s&(p.relative20-p.relative20_d5_0).gt(0)&(p.relative20-p.relative20_d5_0-p.relative20_d10_5).gt(0),'confirmed':s&p.entry_gate,'regime_strength':base&(p.index20.gt(.02)|p.strength_gate),'strength_veto':s}
    t=p[masks[rule]].sort_values(['day','turnover_log','code'],ascending=[True,False,True]).groupby('day').head(2)
    if rule=='strength_veto' and p.risk_active.any():t=t[t.risk_score.le(.5)]
    return t

def evaluate(t,days,fee,stress):
    try:from research_v30.regime_portfolio import portfolio
    except ModuleNotFoundError:from regime_portfolio import portfolio
    k=t[t.label.ge(0)];n=net(k.r5,fee);win=n.ge(3)&k.mae5.gt(-5);risk=n.le(-5)|k.mae5.le(-5)
    return dict(candidates=len(t),clean_winners=int(win.sum()),adverse_rate=risk.mean(),**portfolio(t,days,H,fee,stress))
def freeze(records):
    b=records['core'];passed=[]
    for rule in RULES[1:-1]:
        a=records[rule]
        if b['clean_winners']>=8 and a['trades']>=12 and a['unknown']/a['trades']<=.05 and a['clean_winners']>=.9*b['clean_winners'] and a['adverse_rate']<=b['adverse_rate'] and min(a['terminal_return_pct']-b['terminal_return_pct'],a['recovery']-b['recovery'])>1:passed.append(rule)
    return max(passed,key=lambda r:(records[r]['terminal_return_pct'],r)) if passed else 'core'
def compare(z,days):
    from lightgbm import LGBMClassifier
    z=z.copy();z['label']=labels(z);rows=[];calrows=[]
    for start,end in FOLDS:
        cs=start-60;tr=z[(z.seq+H<cs)&z.core&z.label.ge(0)];cal=z[(z.seq>=cs)&(z.seq+H<start)].copy();te=z[(z.seq>=start)&(z.seq+H<=end)].copy()
        assert (tr.seq+H<cs).all() and (cal.seq+H<start).all() and (te.seq>=start).all()
        y=tr.label.eq(2);trained=y.nunique()==2 and y.value_counts().min()>=100
        for p in (cal,te):p['risk_score']=0.;p['risk_active']=False
        if trained:
            cols=list(SEQUENCE)+['index20'];m=LGBMClassifier(n_estimators=60,learning_rate=.03,num_leaves=7,min_child_samples=100,reg_lambda=5,random_state=0,n_jobs=2,verbosity=-1).fit(tr[cols],y.astype(int))
            for p in (cal,te):p['risk_score']=m.predict_proba(p[cols])[:,1]
        for scope in (100,300):
            c=cal[cal['rank']<=scope].copy();p=te[te['rank']<=scope].copy();active=bool(trained and len(candidates(c,'strength'))>=20)
            c['risk_active']=active;p['risk_active']=active;records={}
            for rule in RULES[:-1]:
                t=candidates(c,rule);a=evaluate(t,days[cs:start],.006,0.);b=evaluate(t,days[cs:start],.006,1.);records[rule]=dict(a,recovery=b['terminal_return_pct'])
            chosen=freeze(records)
            for rule,r in records.items():calrows.append(dict(fold_start=days[start],scope=scope,rule=rule,chosen=chosen,risk_active=active,**r))
            for rule in RULES:
                t=candidates(p,chosen if rule=='adaptive' else rule)
                assert t.groupby('day').size().le(2).all() and not t.duplicated(['day','code']).any() and t.core.all()
                for fee in (.003,.006):
                    for stress in (0.,1.):rows.append(dict(fold_start=days[start],scope=scope,rule=rule,chosen=chosen if rule=='adaptive' else rule,fee_bps=round(fee*20000),unknown_multiplier=stress,risk_active=active,**evaluate(t,days[start:end+1],fee,stress)))
        print('fold',days[start],flush=True)
    return pd.DataFrame(rows),pd.DataFrame(calrows)
def run(cache,root,out):
    try:
        from research_v30.pde_core_compare import reconstruct
        from research_v30.pde_regime import index_feature
    except ModuleNotFoundError:
        from pde_core_compare import reconstruct
        from pde_regime import index_feature
    src=root/'NOVA_KRX_20231126_20261125.zip'
    for p,h in [(cache,'af57d58f8438865d6613d817e7e64d90d08675d160a15947573c5a16833cde5c'),(src,'b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753')]:
        with p.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==h
    with cache.open('rb') as f:q,days=pickle.load(f)
    assert len(q)==966400
    z,_=prepare(q,days);flags=reconstruct(src,root,days,z.code.unique(),include_factors=True);z=z.merge(flags,on=['day','code'],validate='one_to_one',how='left');z['index20']=z.day.map(index_feature(root,days));assert z.core.notna().all() and np.isfinite(z.index20).all();print('matched',len(z),flush=True)
    a,b=compare(z,days);assert len(a)==256 and len(b)==56 and not a.duplicated(['fold_start','scope','rule','fee_bps','unknown_multiplier']).any()
    a.to_csv(out/'nova_pde_adaptive_core_replay.csv',index=False);b.to_csv(out/'nova_pde_adaptive_core_calibration.csv',index=False)
    print(a.query('scope==300 and fee_bps==120').groupby(['rule','unknown_multiplier']).agg({'terminal_return_pct':'mean','clean_winners':'sum','candidates':'sum','trades':'sum','adverse_rate':'mean'}).to_string());print(b.query('scope==300 and rule=="core"')[['fold_start','chosen','risk_active','clean_winners','trades']].to_string(index=False))
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
