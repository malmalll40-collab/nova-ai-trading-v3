"""Research-only counterfactual: isolate the existing market gate.
This is not a new production strategy. Never mutates frozen features or selector.
"""
import numpy as np
import pandas as pd
from research_energy_pro.feature_bridge import FIELDS,NAMES,factor_masks,index_inputs
from research_energy_pro.pps_robustness import regimes
from research_energy_pro.pps import flags

# Intentionally duplicate the frozen compute equations for diagnostics only.
# Check full feature parity against existing historical base before evaluation.
def diagnostic_features(raw,idx,days):
    d=raw.rename(columns=dict(zip(FIELDS[3:],NAMES))).merge(idx,on=['market','BAS_DD'],validate='many_to_one').sort_values(['ISU_CD','BAS_DD']).reset_index(drop=True)
    d['seq']=d.BAS_DD.map(dict(zip(days,range(len(days)))))
    valid=(d.Close>0)&(d.Open>0)&(d.Low>0)&(d.Low<=d[['Open','Close']].min(axis=1))&(d.High>=d[['Open','Close']].max(axis=1))&(d.Volume>0)&(d.Shares>0)&(d.Cap==d.Close*d.Shares)
    boundary=(d.ISU_CD!=d.ISU_CD.shift())|(d.seq.diff()!=1)|(d.Close-d.Delta!=d.Close.shift())|(d.Shares!=d.Shares.shift())|(d.market!=d.market.shift())|~valid|~valid.shift(fill_value=False)
    d['seg']=boundary.cumsum();d=d[valid].reset_index(drop=True);g=d.groupby('seg',sort=False)
    def roll(s,n,op,*args):return getattr(s.groupby(d.seg,sort=False).rolling(n),op)(*args).reset_index(level=0,drop=True).reindex(d.index)
    def lag(s,n=1):return s.groupby(d.seg,sort=False).shift(n)
    def ewm(s,**kw):return s.groupby(d.seg,sort=False).ewm(adjust=False,**kw).mean().reset_index(level=0,drop=True).reindex(d.index)
    c=d.Close.astype(float);prev=g.Close.shift();tr=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1)
    atr=roll(tr,14,'mean');atr20=roll(tr,20,'mean');atr5=roll(tr,5,'mean');v20=roll(lag(d.Volume),20,'mean');rvol=d.Volume/v20.replace(0,np.nan)
    d['ema20']=ewm(c,span=20);d['ema50']=ewm(c,span=50);d['ema50_lag5']=lag(d.ema50,5);d['prev_close']=prev;diff=c-prev;gain=ewm(diff.clip(lower=0),alpha=1/14);loss=ewm(-diff.clip(upper=0),alpha=1/14);ratio=gain/loss.replace(0,np.nan);d['rsi']=(100-100/(1+ratio)).where(ratio.notna(),pd.Series(np.where(gain>0,100,50),index=d.index));d['atr']=atr;d['p_high20']=roll(lag(d.High),20,'max');d['ret20']=c/g.Close.shift(20)-1;d['vol_ratio']=rvol
    masks=factor_masks(d)
    d['core']=masks.market_gate & masks.trend_gate & masks.risk_gate & (masks.strength_gate | masks.entry_gate)
    d['stock_gate']=masks.trend_gate & masks.risk_gate & (masks.strength_gate | masks.entry_gate)
    d['market_gate']=masks.market_gate
    width=(roll(d.High,10,'max')-roll(d.Low,10,'min'))/roll(d.Low,10,'min')
    mult=((2*c-d.High-d.Low)/(d.High-d.Low).replace(0,np.nan)).fillna(0)
    cmf=roll(mult*d.Volume,20,'sum')/roll(d.Volume,20,'sum')
    bb=4*roll(c,20,'std')/roll(c,20,'mean');bb_cut=roll(lag(bb),120,'quantile',.2)
    d['turnover_log']=np.log1p(roll(d.Turnover,20,'median'))
    eligible=(g.cumcount()>=144)&np.isfinite(bb_cut)&np.isfinite(d.idx_ret20)&(atr/c).gt(0)&(atr/c).le(.1)&np.isfinite(d.turnover_log)
    d['ret5']=c/lag(c,5)-1;d['atr_pct']=atr/c;d['compression']=atr5/atr20
    d['range_ratio']=width/lag(width,10);d['cmf_value']=cmf
    d['ret1']=c/prev-1;d['relative20']=d.ret20-d.idx_ret20
    d['close_position']=(c-d.Low)/(d.High-d.Low).where(d.High>d.Low)
    d['breakout20']=c>d.p_high20;d['risk_gate']=masks.risk_gate
    cols=['BAS_DD','ISU_CD','market','core','stock_gate','market_gate','turnover_log','atr_pct','compression','ret5','range_ratio','cmf_value','ret20','ret1','relative20','close_position','breakout20','risk_gate','rsi','vol_ratio']
    return d.loc[eligible,cols].rename(columns={'BAS_DD':'day','ISU_CD':'code'}).copy()

def aggregate(a,opportunities):
    n=len(a);k=a[a.net_pct.notna()]
    return dict(selected=n,known=len(k),unknown=n-len(k),opportunity_market_days=opportunities,
        positive_pct=float(k.net_pct.gt(0).mean()*100) if len(k) else None,
        mean_net_pct=float(k.net_pct.mean()) if len(k) else None,
        stress_mean_known_pct=float(k.stress_pct.mean()) if len(k) else None,
        mae3_pct=float(k.mae_pct.le(-3).mean()*100) if len(k) else None,
        stress_per_slot_pct=float((k.stress_pct.sum()-100*(n-len(k)))/(2*opportunities)) if opportunities else None)

def compare(features,panel,regime):
    if features.duplicated(['day','code']).any() or panel.duplicated(['day','code']).any() or regime.duplicated(['day','market']).any():raise ValueError('duplicate')
    q=features.merge(regime,on=['day','market'],how='inner',validate='many_to_one')
    results={}
    # Fixed, outcome-free diagnostic policy: same turnover rank, two slots
    # per market/day, ATR <= 4%, stock gates, and no market gate.
    # Not the production global two-slot selector. No parameter search.
    for g in ('UP','SIDEWAYS','DOWN','UNKNOWN'):
        opportunities=int(regime.regime.eq(g).sum())
        z=q[q.regime.eq(g)].sort_values(['day','market','turnover_log','code'],ascending=[True,True,False,True])
        pool=z.groupby(['day','market'],sort=False).head(300)
        chosen=pool[pool.stock_gate & pool.atr_pct.le(.04)].groupby(['day','market'],sort=False).head(2)
        # Same eligible pool and same ranking; market filter only differs.
        original=pool[pool.core & pool.atr_pct.le(.04)].groupby(['day','market'],sort=False).head(2)
        def joined(x):
            a=x[['day','code','market']].merge(panel,on=['day','code','market'],how='left',validate='one_to_one')
            ready=np.isfinite(a[['net_pct','stress_pct','mae_pct']]).all(axis=1)
            a.loc[~ready,['net_pct','stress_pct','mae_pct']]=np.nan
            return a
        a,b=joined(chosen),joined(original)
        results[g]=dict(eligible_stock_rows=len(z),market_gate_pass_rows=int(z.market_gate.sum()),
                        stock_gate_pass_rows=int(z.stock_gate.sum()),
                        unchanged_market_gate=aggregate(b,opportunities),
                        counterfactual_no_market_gate=aggregate(a,opportunities))
    return results

def assess(raw,idx,days,base,panel,source_sha):
    inputs,_=index_inputs(idx,days)
    parts=[diagnostic_features(raw[raw.market.eq(m)],inputs[inputs.market.eq(m)],days) for m in ('KOSPI','KOSDAQ')]
    f=pd.concat(parts,ignore_index=True)
    cols=list(base.columns)
    pd.testing.assert_frame_equal(f[cols].sort_values(['day','code']).reset_index(drop=True),
                                  base[cols].sort_values(['day','code']).reset_index(drop=True),check_dtype=False,rtol=1e-10,atol=1e-12)
    mature=days[:-5]
    r=regimes(idx,days)
    q=compare(f[f.day.isin(mature)],panel[panel.day.isin(mature)],r[r.day.isin(mature)])
    from research_energy_pro.regime_recovery import assess as recovery_assess
    recovery=recovery_assess(f,panel,r,days)
    from research_energy_pro.recovery_confirmation import assess as confirm_assess
    confirmation=confirm_assess(f,panel,r,idx,days,recovery)
    return dict(version='NOVA-REGIME-GATE-DIAGNOSTIC-V1',source_sha256=source_sha,recovery=recovery,confirmation=confirmation,
        frozen_feature_parity=True,scope='two slots per market-day; not production global selector',
        regimes=q,retrospective_only=True,independent_future_verified=False,live_promotion_authorized=False,orders_enabled=False)
