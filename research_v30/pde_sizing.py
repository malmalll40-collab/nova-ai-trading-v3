"""Offline risk sizing; preserve original 5-Core candidates."""
import hashlib,pickle,sys
from pathlib import Path
import numpy as np,pandas as pd
try:from research_v30.pde_sequence import prepare,labels,net,FOLDS,H,SEQUENCE
except ModuleNotFoundError:from pde_sequence import prepare,labels,net,FOLDS,H,SEQUENCE
RULES=('core','fixed75','fixed50','linear','step','reverse')
def weights(p,rule,active):
    if rule=='core':return np.ones(len(p))
    if rule=='fixed75':return np.full(len(p),.75)
    if rule=='fixed50':return np.full(len(p),.5)
    if not active:return np.full(len(p),.75)
    s=p.risk_score.to_numpy(float)
    if not np.isfinite(s).all() or not ((s>=0)&(s<=1)).all():raise ValueError('invalid score')
    return {'linear':1-.5*s,'step':np.where(s>.5,.5,1.),'reverse':.5+.5*s}[rule]
def portfolio(t,days,fee,stress):
    byday={k:v[['code','r5','weight']].to_records(index=False).tolist() for k,v in t.groupby('day')};cash=100.;pos=[];pending=[];trades=unknown=dup=capacity=0;invested=unknown_cap=0.
    for day in days:
        for code,gross,w in pending:
            if any(p[0]==code for p in pos):dup+=1;continue
            ticket=10*w
            if len(pos)>=10 or cash<ticket-1e-9:capacity+=1;continue
            mult=(1+gross/100)*(1-fee)/(1+fee) if np.isfinite(gross) else stress
            if not np.isfinite(gross):unknown+=1;unknown_cap+=ticket
            cash-=ticket;invested+=ticket;trades+=1;pos.append((code,H,ticket*mult))
        keep=[]
        for code,left,proceeds in pos:
            if left==1:cash+=proceeds
            else:keep.append((code,left-1,proceeds))
        pos=keep;pending=byday.get(day,[])
    assert not pos and not pending and trades+dup+capacity==len(t)
    return dict(trades=trades,unknown=unknown,duplicate_skips=dup,capacity_skips=capacity,terminal_return_pct=cash-100,invested=invested,unknown_cap=unknown_cap)
def compare(z,days):
    from lightgbm import LGBMClassifier
    z=z.copy();z['label']=labels(z);rows=[]
    for start,end in FOLDS:
        cs=start-60;tr=z[(z.seq+H<cs)&z.core&z.label.ge(0)];cal=z[(z.seq>=cs)&(z.seq+H<start)&z.core];te=z[(z.seq>=start)&(z.seq+H<=end)&z.core].copy()
        assert (tr.seq+H<cs).all() and (cal.seq+H<start).all() and (te.seq>=start).all()
        y=tr.label.eq(2);trained=y.nunique()==2 and y.value_counts().min()>=100;te['risk_score']=.5
        if trained:
            cols=list(SEQUENCE)+['index20'];m=LGBMClassifier(n_estimators=60,learning_rate=.03,num_leaves=7,min_child_samples=100,reg_lambda=5,random_state=0,n_jobs=2,verbosity=-1).fit(tr[cols],y.astype(int));te['risk_score']=m.predict_proba(te[cols])[:,1]
        for scope in (100,300):
            def top(p):return p[p['rank']<=scope].sort_values(['day','turnover_log','code'],ascending=[True,False,True]).groupby('day').head(2).copy()
            b=top(te);active=bool(trained and len(top(cal))>=20);k=b[b.label.ge(0)]
            for rule in RULES:
                t=b.copy();t['weight']=weights(t,rule,active);assert t.weight.between(.5,1.).all()
                for fee in (.003,.006):
                    n=net(k.r5,fee);win=n.ge(3)&k.mae5.gt(-5);risk=n.le(-5)|k.mae5.le(-5)
                    for stress in (0.,1.):rows.append(dict(fold_start=days[start],scope=scope,rule=rule,active=active,fee_bps=round(fee*20000),unknown_multiplier=stress,candidates=len(t),clean_winners=int(win.sum()),candidate_adverse_rate=risk.mean(),mean_requested_weight=t.weight.mean(),weighted_candidate_adverse_rate=np.average(risk,weights=t.loc[k.index,'weight']) if len(k) else np.nan,**portfolio(t,days[start:end+1],fee,stress)))
        print('fold',days[start],flush=True)
    return pd.DataFrame(rows)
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
    a=compare(z,days);assert len(a)==192 and not a.duplicated(['fold_start','scope','rule','fee_bps','unknown_multiplier']).any();a.to_csv(out,index=False)
    print(a.query('scope==300 and fee_bps==120').groupby(['rule','unknown_multiplier']).agg({'terminal_return_pct':'mean','clean_winners':'sum','candidates':'sum','trades':'sum','invested':'sum','weighted_candidate_adverse_rate':'mean'}).to_string(),flush=True)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
