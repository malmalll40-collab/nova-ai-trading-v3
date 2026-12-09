"""Frozen offline research batch: regime rescue, pattern discovery, entry/exit,
confidence and chronological candidate review. No production imports or writes.
"""
import numpy as np
import pandas as pd
H=5
RULES=("breakout","down_reclaim","side_release","transition","failed_bear_reclaim","compression_reversal")
POLICIES=("next_open","limit_half_atr","atr_2_3","atr_1_5_2_5","regime_atr")

def features(g,idx):
    c,o,h,l,v=(g[k].astype(float) for k in ("close","open","high","low","vol"))
    p=c.shift();tr=pd.concat([h-l,(h-p).abs(),(l-p).abs()],axis=1).max(axis=1)
    atr=tr.rolling(14).mean();ema=c.ewm(span=20,adjust=False).mean()
    vr=v/v.shift().rolling(20).mean()
    prior=g.day.map(idx).shift();ret=prior/prior.shift(20)-1
    iv=prior.pct_change(fill_method=None).rolling(20).std(ddof=0)
    state=pd.Series(np.select([ret.isna()|iv.isna(),iv>.04,ret<-.03,ret>.03],["U","V","D","A"],default="S"),index=g.index)
    safe=(atr/c).between(.003,.08)&(c<=ema+2.5*atr)&(np.arange(len(g))>=65)&state.ne("U")
    base=(c>h.shift().rolling(20).max())&(vr>=1.2)
    width=4*c.rolling(20).std(ddof=0)/c.rolling(20).mean()
    quiet=width.shift()<=width.shift().rolling(40).quantile(.25)
    reclaim=(p<=ema.shift())&(c>ema)&(c>p)
    # Bearish harami and subsequent recovery of its body high (past five bars only).
    rng=h-l;b=(c-o).abs();top=np.maximum(c,o);bot=np.minimum(c,o)
    harami=(c.shift(2)>c.shift(7))&((c>o)&(b>=.6*rng)&(rng>0)).shift(1,fill_value=False)&(top<=top.shift())&(bot>=bot.shift())&(b<=.5*b.shift())&(b>.1*rng)&(c<o)
    warning_top=top.where(harami).shift().rolling(5,min_periods=1).max()
    rules=pd.DataFrame(dict(breakout=base,down_reclaim=state.eq("D")&reclaim&(vr>=1.2),side_release=state.eq("S")&quiet&(c>h.shift().rolling(10).max())&(vr>=1.2),transition=state.eq("S")&state.shift().eq("D")&reclaim&(vr>=1.2),failed_bear_reclaim=warning_top.notna()&(p<=warning_top)&(c>warning_top)&(c>ema)&(vr>=1.2),compression_reversal=quiet&reclaim&(c/c.shift(20)-1>ret)&(vr>=1.2)),index=g.index)
    return rules.fillna(False)&safe.to_numpy()[:,None],state,atr,safe

def outcome(g,i,atr,state,policy):
    if policy not in POLICIES:raise ValueError("POLICY")
    if i+H>=len(g):return ("unknown",None)
    a=float(atr);entry=float(g.open.iloc[i+1]);intraday=False
    if not np.isfinite(a) or a<=0:raise ValueError("ATR")
    if policy=="limit_half_atr":
        limit=float(g.close.iloc[i])-.5*a
        if limit<=0:return ("no_fill",None)
        if entry>limit:
            if float(g.low.iloc[i+1])>=limit:return ("no_fill",None)
            entry=limit;intraday=True
    brackets={"atr_2_3":(2,3),"atr_1_5_2_5":(1.5,2.5),"regime_atr":(1.5,2.5) if state in ("D","V") else (2,3)}
    exit_=float(g.close.iloc[i+H])
    if policy in brackets:
        stop_n,target_n=brackets[policy];stop=entry-stop_n*a;target=entry+target_n*a
        for j in range(i+1,i+H+1):
            op,lo,hi=map(float,(g.open.iloc[j],g.low.iloc[j],g.high.iloc[j]))
            if j>i+1 and op<=stop:exit_=op;break
            if j>i+1 and op>=target:exit_=op;break
            if lo<=stop:exit_=stop;break
            if hi>=target:exit_=target;break
    return ("resolved",100*(exit_*.997/(entry*1.003)-1))

def events(g,idx,last):
    if len(g)<66:return [],[]
    if g.code.nunique()!=1 or g.day.duplicated().any() or not g.seq.diff().iloc[1:].eq(1).all():raise ValueError("CONTINUITY")
    masks,state,atr,safe=features(g,idx);rows=[];opp=[]
    seq=g.seq.to_numpy();code=str(g.code.iloc[0])
    # Opportunities use identical safe universe, including unknown outcomes.
    for i in np.flatnonzero(safe.to_numpy()):
        known=i+H<len(g);clean=False
        if known:
            entry=float(g.open.iloc[i+1]);net=100*(float(g.close.iloc[i+H])*.997/(entry*1.003)-1)
            clean=net>=3 and float(g.low.iloc[i+1:i+H+1].min())/entry> .95
        opp.append((str(g.day.iloc[i]),str(state.iloc[i]),known,clean,tuple(r for r in RULES if masks[r].iloc[i])))
    for rule in RULES:
        for i in np.flatnonzero(masks[rule].to_numpy()):
            key=(code,rule)
            if seq[i]<=last.get(key,-1):continue
            last[key]=seq[i]+H
            for policy in (POLICIES if rule=="breakout" else ("next_open",)):
                status,net=outcome(g,i,atr.iloc[i],state.iloc[i],policy)
                rows.append(dict(code=code,day=str(g.day.iloc[i]),seq=int(seq[i]),rule=rule,regime=str(state.iloc[i]),policy=policy,status=status,net=net))
    return rows,opp

def metrics(z):
    n=len(z);v=z.loc[z.status.eq("resolved"),"net"];u=int(z.status.eq("unknown").sum());nf=int(z.status.eq("no_fill").sum())
    if n!=len(v)+u+nf:raise ValueError("DENOMINATOR")
    return dict(events=n,resolved=len(v),unknown=u,no_fill=nf,positive=int(v.gt(0).sum()),rise3=int(v.ge(3).sum()),loss5=int(v.le(-5).sum()),net_sum=float(v.sum()),mean_pct=float(v.mean()) if len(v) else None,conservative_per_event_pct=(float(v.sum())-100*u)/n if n else None)

def summarize(rows,opp,cut):
    z=pd.DataFrame(rows,columns=["code","day","seq","rule","regime","policy","status","net"])
    reports=[]
    for (rule,policy),g in z.groupby(["rule","policy"]):
        for regime,x in [("all",g)]+list(g.groupby("regime")):
            for phase,y in [("all",x),("formation",x[x.seq+H<cut]),("review",x[x.seq>=cut])]:
                reports.append(dict(rule=rule,policy=policy,regime=regime,phase=phase,**metrics(y)))
    # Fixed formation-only ranking; no positive conservative result => no selection.
    train=z[(z.seq+H<cut)&z.policy.eq("next_open")];review=z[(z.seq>=cut)&z.policy.eq("next_open")]
    scores={r:metrics(train[train.rule.eq(r)]) for r in RULES}
    base=scores["breakout"]["conservative_per_event_pct"]
    eligible=[r for r in RULES[1:] if scores[r]["resolved"]>=50 and base is not None and scores[r]["conservative_per_event_pct"]>max(0,base)]
    chosen=max(eligible,key=lambda r:(scores[r]["conservative_per_event_pct"],r)) if eligible else None
    # Probability of positive stress net; smoothed formation prevalence by regime,
    # frozen on review. Unknowns not used as labels; compare on known review only.
    calibration=[]
    for rule in RULES:
        a=train[train.rule.eq(rule)&train.status.eq("resolved")];b=review[review.rule.eq(rule)&review.status.eq("resolved")]
        if len(a)<50 or not len(b):continue
        prior=(a.net.gt(0).sum()+1)/(len(a)+2)
        by={k:(g.net.gt(0).sum()+20*prior)/(len(g)+20) for k,g in a.groupby("regime")}
        pred=b.regime.map(by).fillna(prior);actual=b.net.gt(0).astype(int)
        calibration.append(dict(rule=rule,formation=len(a),review=len(b),prior=float(prior),brier=float(((pred-actual)**2).mean()),constant_brier=float(((prior-actual)**2).mean())))
    known=sum(int(x[2]) for x in opp);clean=sum(int(x[3]) for x in opp)
    captures={r:sum(int(x[3] and r in x[4]) for x in opp) for r in RULES}
    return dict(metrics=reports,eligible=len(opp),known=known,unknown=len(opp)-known,clean=clean,captured_clean=captures,formation_choice=chosen,choice_review=metrics(review[review.rule.eq(chosen)]) if chosen else None,calibration=calibration,cut=int(cut),historical_reuse=True,independent_holdout=False,production_parity=False,signal_authorized=False,orders_enabled=False)
