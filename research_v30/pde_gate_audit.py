"""Diagnostic ablation of original 5-Core research gates, never live orders."""
import hashlib,pickle,sys
from pathlib import Path
import numpy as np,pandas as pd
try:
    from research_v30.pde_sequence import prepare,labels,net,FOLDS,H
    from research_v30.pde_alpha import attach_market,alpha_labels
except ModuleNotFoundError:
    from pde_sequence import prepare,labels,net,FOLDS,H
    from pde_alpha import attach_market,alpha_labels
GATES=('market_gate','trend_gate','risk_gate','strength_gate','entry_gate')
GROUPS=('market','trend','risk','confirmation')
RULES=('core','liquidity','omit_market','omit_trend','omit_risk','omit_confirmation','strength_only','entry_only','fill_market','fill_trend','fill_risk','fill_confirmation')
def masks(p):
    m,t,r,s,e=(p[k].astype(bool) for k in GATES);c=s|e
    return pd.DataFrame(dict(core=m&t&r&c,omit_market=t&r&c,omit_trend=m&r&c,omit_risk=m&t&c,omit_confirmation=m&t&r,strength_only=m&t&r&s,entry_only=m&t&r&e),index=p.index)
def failures(p):
    g=pd.DataFrame(dict(market=p.market_gate,trend=p.trend_gate,risk=p.risk_gate,confirmation=p.strength_gate|p.entry_gate),index=p.index)
    return (~g).astype(int).dot(np.array([1,2,4,8]))
def choose(p,rule):
    def top(t):return t.sort_values(['day','turnover_log','code'],ascending=[True,False,True]).groupby('day').head(2)
    if rule=='liquidity':return top(p)
    if not rule.startswith('fill_'):return top(p[p[rule]])
    b=top(p[p.core]);a=top(p[p['omit_'+rule[5:]]&~p.core]);a=a[a.groupby('day').cumcount()<2-a.day.map(b.groupby('day').size()).fillna(0)]
    return pd.concat([b,a]).sort_values(['day','core','turnover_log','code'],ascending=[True,False,False,True])
def compare(z,days):
    try:from research_v30.regime_portfolio import portfolio
    except ModuleNotFoundError:from regime_portfolio import portfolio
    z=z.copy();assert z[list(GATES)].notna().all().all();m=masks(z);assert m.core.equals(z.core.astype(bool));z=z.drop(columns='core').join(m);z['failure']=failures(z);z['label']=labels(z);z['alpha']=alpha_labels(z);rows=[];audit=[]
    for start,end in FOLDS:
        te=z[(z.seq>=start)&(z.seq+H<=end)]
        for scope in (100,300):
            p=te[te['rank']<=scope];b=choose(p,'core');assert (p.failure.eq(0)==p.core).all()
            for f in range(16):
                t=p[p.failure.eq(f)];known=t[t.label.ge(0)];audit.append(dict(fold_start=days[start],scope=scope,failure=f,failed_groups='+'.join(g for i,g in enumerate(GROUPS) if f&(1<<i)) or 'none',rows=len(t),known=len(known),clean=int(known.label.eq(1).sum()),both=int((known.label.eq(1)&known.alpha.eq(1)).sum()),adverse=int(known.label.eq(2).sum())))
            for rule in RULES:
                t=choose(p,rule);assert not t.duplicated(['day','code']).any() and t.groupby('day').size().le(2).all()
                if rule.startswith('fill_'):assert set(b.index)<=set(t.index)
                k=t[t.label.ge(0)]
                for fee in (.003,.006):
                    n=net(k.r5,fee);win=n.ge(3)&k.mae5.gt(-5);risk=n.le(-5)|k.mae5.le(-5)
                    for stress in (0.,1.):rows.append(dict(fold_start=days[start],scope=scope,rule=rule,fee_bps=round(fee*20000),unknown_multiplier=stress,candidates=len(t),clean_winners=int(win.sum()),adverse_rate=risk.mean(),**portfolio(t,days[start:end+1],H,fee,stress)))
        print('fold',days[start],flush=True)
    return pd.DataFrame(rows),pd.DataFrame(audit)
def run(cache,root,out):
    try:from research_v30.pde_core_compare import reconstruct
    except ModuleNotFoundError:from pde_core_compare import reconstruct
    src=root/'NOVA_KRX_20231126_20261125.zip'
    for p,h in [(cache,'af57d58f8438865d6613d817e7e64d90d08675d160a15947573c5a16833cde5c'),(src,'b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753')]:
        with p.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==h
    with cache.open('rb') as f:q,days=pickle.load(f)
    assert len(q)==966400
    z,_=prepare(q,days);z=attach_market(z,root,days);flags=reconstruct(src,root,days,z.code.unique(),include_factors=True);z=z.merge(flags,on=['day','code'],how='left',validate='one_to_one');assert z.core.notna().all() and np.isfinite(z.market_r5).all();print('matched',len(z),flush=True)
    a,b=compare(z,days);assert len(a)==384 and len(b)==128 and not a.duplicated(['fold_start','scope','rule','fee_bps','unknown_multiplier']).any()
    a.to_csv(out/'nova_pde_gate_replay.csv',index=False);b.to_csv(out/'nova_pde_gate_audit.csv',index=False)
    print(a.query('scope==300 and fee_bps==120').groupby(['rule','unknown_multiplier']).agg({'terminal_return_pct':'mean','clean_winners':'sum','candidates':'sum','trades':'sum','adverse_rate':'mean'}).to_string());print(b.query('scope==300').groupby(['failure','failed_groups']).sum(numeric_only=True).to_string())
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
