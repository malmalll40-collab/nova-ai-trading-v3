"""Outcome-free feature bridge extracted from reviewed historical equations; no activation."""
import hashlib,zipfile
import numpy as np,pandas as pd
FIELDS=['market','BAS_DD','ISU_CD','TDD_CLSPRC','CMPPREVDD_PRC','TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','ACC_TRDVOL','ACC_TRDVAL','MKTCAP','LIST_SHRS']
NAMES=['Close','Delta','Open','High','Low','Volume','Turnover','Cap','Shares']
def factor_masks(f):
    # core_comparison._core_at and engine.feature_frame at 012a5a5.
    px=f.Close;atr=f.atr
    market=(f.idx_close>f.idx_ma20)&(f.idx_ma20>f.idx_ma50)&(f.idx_ret20>=0)&(f.idx_vol20<=.04)
    trend=(px>f.ema20)&(f.ema20>f.ema50)&(f.ema50>f.ema50_lag5)
    strength=(f.ret20>0)&(f.ret20-f.idx_ret20>0)&f.rsi.between(45,78)
    entry=((px>f.p_high20)&(f.vol_ratio>=1.1))|((f.Low<=f.ema20+.45*atr)&(px>=f.ema20)&(px>f.prev_close)&(f.vol_ratio>=.85))
    risk=(atr/px).between(.003,.08)&(f.Volume>0)&(px<=f.ema20+2.5*atr)
    return pd.DataFrame(dict(market_gate=market,trend_gate=trend,risk_gate=risk,strength_gate=strength,entry_gate=entry),index=f.index)

def core_mask(f):
    g=factor_masks(f)
    return g.market_gate & g.trend_gate & g.risk_gate & (g.strength_gate | g.entry_gate)

def load_archive(path,expected_sha):
    with open(path,'rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=expected_sha:raise ValueError('archive hash mismatch')
    with zipfile.ZipFile(path) as z:
        names=[n for n in z.namelist() if n.startswith(('KOSPI_','KOSDAQ_')) and n.endswith('.csv')]
        if not names:raise ValueError('missing market files')
        return pd.concat([pd.read_csv(z.open(n),usecols=FIELDS,dtype={'BAS_DD':str,'ISU_CD':str}) for n in names],ignore_index=True)

def index_inputs(i,days):
    result=[];returns=[]
    for market in ('KOSPI','KOSDAQ'):
        p=i[i.market.eq(market)].set_index('day').sort_index().close
        if list(p.index)!=days or not np.isfinite(p).all() or not p.gt(0).all():raise ValueError('incomplete index')
        p=p.shift(1);r=p/p.shift(20)-1;returns.append(r)
        result.append(pd.DataFrame({'BAS_DD':p.index,'market':market,'index_ret20':r.values,'idx_close':p.values,'idx_ma20':p.rolling(20).mean().values,'idx_ma50':p.rolling(50).mean().values,'idx_ret20':r.values,'idx_vol20':p.pct_change(fill_method=None).rolling(20).std(ddof=0).values}))
    return pd.concat(result),sum(returns)/2

def compute(raw,idx,days):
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
    d['core']=core_mask(d)
    width=(roll(d.High,10,'max')-roll(d.Low,10,'min'))/roll(d.Low,10,'min')
    mult=((2*c-d.High-d.Low)/(d.High-d.Low).replace(0,np.nan)).fillna(0)
    cmf=roll(mult*d.Volume,20,'sum')/roll(d.Volume,20,'sum')
    bb=4*roll(c,20,'std')/roll(c,20,'mean');bb_cut=roll(lag(bb),120,'quantile',.2)
    d['turnover_log']=np.log1p(roll(d.Turnover,20,'median'))
    eligible=(g.cumcount()>=144)&np.isfinite(bb_cut)&np.isfinite(d.idx_ret20)&(atr/c).gt(0)&(atr/c).le(.1)&np.isfinite(d.turnover_log)
    d['ret5']=c/lag(c,5)-1;d['atr_pct']=atr/c;d['compression']=atr5/atr20
    d['range_ratio']=width/lag(width,10);d['cmf_value']=cmf
    cols=['BAS_DD','ISU_CD','core','turnover_log','atr_pct','compression','ret5','range_ratio','cmf_value','ret20']
    return d.loc[eligible,cols].rename(columns={'BAS_DD':'day','ISU_CD':'code'}).copy()

def build(raw,indices,days,day):
    # Never accept later dates. Official calendar, inventory and source publication must be authenticated externally.
    if not days or days!=sorted(set(days)) or days[-1]!=day or sorted(raw.BAS_DD.unique())!=days or sorted(indices.day.unique())!=days:raise ValueError('as-of/calendar mismatch')
    if raw.duplicated(['BAS_DD','ISU_CD']).any() or indices.duplicated(['day','market']).any():raise ValueError('duplicate source')
    if set(raw.market)!={'KOSPI','KOSDAQ'} or set(indices.market)!={'KOSPI','KOSDAQ'} or not raw.groupby('BAS_DD').market.nunique().eq(2).all():raise ValueError('market mismatch')
    if not raw.ISU_CD.str.fullmatch(r'[0-9A-Z]{6}').all():raise ValueError('code mismatch')
    idx,_=index_inputs(indices,days)
    parts=[]
    for m in ('KOSPI','KOSDAQ'):
        q=compute(raw[raw.market.eq(m)],idx[idx.market.eq(m)],days)
        parts.append(q[q.day.eq(day)])
    return pd.concat(parts,ignore_index=True)
