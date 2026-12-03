"""Fixed, causal indicator experiments. Never used by the production signal engine."""
import numpy as np
import pandas as pd

LANES=("breakout","squeeze_release","month_vwap","relative_strength","combined")
def features(bars,benchmark):
    """Input: one continuous, corporate-action checked daily segment, chronological."""
    if not bars.index.is_unique or not bars.index.is_monotonic_increasing:
        raise ValueError("invalid chronology")
    b=bars[["Open","High","Low","Close","Volume"]].astype(float)
    if not np.isfinite(b).all().all() or (b<=0).any().any() or (b.Low>b[["Open","Close"]].min(axis=1)).any() or (b.High<b[["Open","Close"]].max(axis=1)).any():
        raise ValueError("invalid bars")
    c=b.Close;v=b.Volume;prev=c.shift(1)
    tr=pd.concat([b.High-b.Low,(b.High-prev).abs(),(b.Low-prev).abs()],axis=1).max(axis=1)
    atr=tr.ewm(alpha=1/20,adjust=False,min_periods=20).mean()
    mid=c.rolling(20).mean();sd=c.rolling(20).std(ddof=0)
    km=c.ewm(span=20,adjust=False,min_periods=20).mean()
    squeeze=(mid-2*sd>km-1.5*atr)&(mid+2*sd<km+1.5*atr)
    release=squeeze.shift(1,fill_value=False)&~squeeze&(c>mid)&(c>prev)
    month=b.index.to_period("M")
    avwap=(((b.High+b.Low+c)/3)*v).groupby(month).cumsum()/v.groupby(month).cumsum()
    # First partial month of a segment is not a valid monthly anchor.
    avwap=avwap.where(month!=month[0])
    index=benchmark.reindex(b.index)
    rs=c/c.shift(20)-index/index.shift(20)
    base=(c>b.High.shift(1).rolling(20).max())&(v>=1.2*v.shift(1).rolling(20).mean())
    ready=(np.arange(len(b))>=50)&avwap.notna()&rs.notna()&atr.notna()
    return pd.DataFrame({"ready":ready,"breakout":base&ready,
        "squeeze_release":base&release&ready,"month_vwap":base&(c>avwap)&ready,
        "relative_strength":base&(rs>0)&ready,
        "combined":base&release&(c>avwap)&(rs>0)&ready,
        "squeeze":squeeze,"monthly_vwap":avwap,"relative_return20":rs},index=b.index)

def forward_returns(bars,horizon=5,cost_bps=15):
    """Signal after close t; t+1 open, t+5 close, two-sided costs."""
    if horizon!=5 or not 0<=cost_bps<=100:raise ValueError("fixed horizon / cost")
    return (bars.Close.shift(-horizon)/bars.Open.shift(-1)-1)*100-2*cost_bps/100

def self_test():
    i=pd.bdate_range("2024-01-01",periods=150)
    c=pd.Series(np.linspace(100,150,len(i)),index=i)
    b=pd.DataFrame({"Open":c,"High":c+2,"Low":c-2,"Close":c,"Volume":1000})
    idx=pd.Series(np.linspace(100,110,len(i)),index=i)
    full=features(b,idx)
    for n in (60,100,130):
        pd.testing.assert_frame_equal(full.iloc[:n],features(b.iloc[:n],idx.iloc[:n]))
    assert all((~full[k]|full.breakout).all() for k in LANES[1:])
    assert forward_returns(b).tail(5).isna().all()
    assert np.isclose(forward_returns(b).iloc[0],(c.iloc[5]/c.iloc[1]-1)*100-.3)
    assert not full.ready.iloc[:50].any()
    print("Causal feature prefix parity, subset and next-open execution checks passed")

if __name__=="__main__":self_test()
