"""Frozen research feature bridge; no future labels, no network or orders."""
import numpy as np
import pandas as pd

FIELDS=['market','BAS_DD','ISU_CD','TDD_CLSPRC','CMPPREVDD_PRC','TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','ACC_TRDVOL','ACC_TRDVAL','MKTCAP','LIST_SHRS']
NAMES=['Close','Delta','Open','High','Low','Volume','Turnover','Cap','Shares']

def build(raw,indices,days):
    if not days or days!=sorted(set(days)) or any(len(x)!=8 or not x.isdigit() for x in days):
        raise ValueError('invalid session calendar')
    if raw.duplicated(['BAS_DD','ISU_CD']).any() or indices.duplicated(['day','market']).any():
        raise ValueError('duplicate source')
    if sorted(raw.BAS_DD.unique())!=days or sorted(indices.day.unique())!=days:
        raise ValueError('calendar mismatch')
    if set(raw.market)!={'KOSPI','KOSDAQ'} or set(indices.market)!={'KOSPI','KOSDAQ'} or not raw.groupby('BAS_DD').market.nunique().eq(2).all():
        raise ValueError('market mismatch')
    if not raw.ISU_CD.str.fullmatch(r'[0-9A-Z]{6}').all():raise ValueError('invalid code')
    ix=[]
    for market in ('KOSPI','KOSDAQ'):
        p=indices[indices.market.eq(market)].set_index('day').sort_index().close
        if list(p.index)!=days or not np.isfinite(p).all() or not p.gt(0).all():raise ValueError('incomplete index')
        p=p.shift(1);r=p/p.shift(20)-1
        ix.append(pd.DataFrame({'BAS_DD':p.index,'market':market,'idx_close':p.values,'idx_ma20':p.rolling(20).mean().values,'idx_ma50':p.rolling(50).mean().values,'idx_ret20':r.values,'idx_vol20':p.pct_change(fill_method=None).rolling(20).std(ddof=0).values}))
    d=raw[FIELDS].rename(columns=dict(zip(FIELDS[3:],NAMES))).merge(pd.concat(ix),on=['market','BAS_DD'],validate='many_to_one').sort_values(['ISU_CD','BAS_DD']).reset_index(drop=True)
    d['seq']=d.BAS_DD.map(dict(zip(days,range(len(days)))))
    valid=(d.Close>0)&(d.Open>0)&(d.Low>0)&(d.Low<=d[['Open','Close']].min(axis=1))&(d.High>=d[['Open','Close']].max(axis=1))&(d.Volume>0)&(d.Shares>0)&(d.Cap==d.Close*d.Shares)
    boundary=(d.ISU_CD!=d.ISU_CD.shift())|(d.seq.diff()!=1)|(d.Close-d.Delta!=d.Close.shift())|(d.Shares!=d.Shares.shift())|(d.market!=d.market.shift())|~valid|~valid.shift(fill_value=False)
    d['seg']=boundary.cumsum();d=d[valid].reset_index(drop=True);g=d.groupby('seg',sort=False)
    def roll(s,n,op,*args):return getattr(s.groupby(d.seg,sort=False).rolling(n),op)(*args).reset_index(level=0,drop=True).reindex(d.index)
    def lag(s,n=1):return s.groupby(d.seg,sort=False).shift(n)
    def ewm(s,**kw):return s.groupby(d.seg,sort=False).ewm(adjust=False,**kw).mean().reset_index(level=0,drop=True).reindex(d.index)
    c=d.Close.astype(float);prev=g.Close.shift();tr=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1)
    atr=roll(tr,14,'mean');rvol=d.Volume/roll(lag(d.Volume),20,'mean').replace(0,np.nan)
    ema20=ewm(c,span=20);ema50=ewm(c,span=50);diff=c-prev;gain=ewm(diff.clip(lower=0),alpha=1/14);loss=ewm(-diff.clip(upper=0),alpha=1/14);ratio=gain/loss.replace(0,np.nan);rsi=(100-100/(1+ratio)).where(ratio.notna(),pd.Series(np.where(gain>0,100,50),index=d.index));ret20=c/g.Close.shift(20)-1
    market=(d.idx_close>d.idx_ma20)&(d.idx_ma20>d.idx_ma50)&(d.idx_ret20>=0)&(d.idx_vol20<=.04)
    trend=(c>ema20)&(ema20>ema50)&(ema50>lag(ema50,5))
    strength=(ret20>0)&(ret20-d.idx_ret20>0)&rsi.between(45,78)
    entry=((c>roll(lag(d.High),20,'max'))&(rvol>=1.1))|((d.Low<=ema20+.45*atr)&(c>=ema20)&(c>prev)&(rvol>=.85))
    risk=(atr/c).between(.003,.08)&(d.Volume>0)&(c<=ema20+2.5*atr)
    bb=4*roll(c,20,'std')/roll(c,20,'mean');bb_cut=roll(lag(bb),120,'quantile',.2)
    d['core']=market&trend&risk&(strength|entry);d['atr_pct']=atr/c;d['rvol_now']=rvol;d['volume_persistence']=roll(rvol.ge(1.2).astype(float),3,'sum');d['turnover_log']=np.log1p(roll(d.Turnover,20,'median'))
    eligible=(g.cumcount()>=144)&np.isfinite(bb_cut)&np.isfinite(d.idx_ret20)&(atr/c).gt(0)&(atr/c).le(.1)&np.isfinite(d.turnover_log)
    cols=['BAS_DD','ISU_CD','core','atr_pct','rvol_now','volume_persistence','turnover_log']
    return d.loc[eligible,cols].rename(columns={'BAS_DD':'day','ISU_CD':'code'}).sort_values(['day','turnover_log','code'],ascending=[True,False,True]).reset_index(drop=True)
