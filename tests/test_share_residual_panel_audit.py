import numpy as np
import pandas as pd
import pytest
import nova_share_residual_panel_audit as a

def frame(n=90):
    x=np.arange(n);c=100+x*.1+np.sin(x)
    return pd.DataFrame(dict(day=pd.date_range("2024-01-01",periods=n).strftime("%Y%m%d"),code="X",seq=x,close=c,open=c-.1,high=c+1,low=c-1,value=100000.,vol=1000.,shares=10000.))

def test_share_change_normalization():
    g=frame(40)
    g.loc[20:,["vol","shares"]]*=2
    q=a.turnover_features(g)
    assert q.loc[20,"raw"]==2 and q.loc[20,"normalized"]==1
    assert q.loc[20,"share_change"] and not q.loc[19,"share_change"]
    assert not q.loc[39,"normalized"]>1.4
    assert q.stress.tail(5).isna().all()
    g.loc[20,"shares"]=0
    with pytest.raises(ValueError,match="VOLUME_SCOPE"):a.turnover_features(g)

def test_residual_prefix_and_empty():
    g=frame();x=np.arange(len(g));idx=dict(zip(g.day,100+x*.1+np.cos(x)))
    p=a.residual_features(g.iloc[:80],idx);q=a.residual_features(g,idx)
    cols=["relative20_lag","residual20","residual5","residual15_skip5"]
    assert len(p)>0
    pd.testing.assert_frame_equal(p[cols],q.loc[p.index,cols])
    g[["high","low"]]=g[["high","low"]].assign(high=g.close*2,low=g.close*.5)
    assert a.residual_features(g,idx).empty

def test_selection_no_refill():
    q=pd.DataFrame(dict(day=["20240101"]*3,code=["A","B","C"],residual5=[-3.,-2.,-1.],stress=[np.nan,2.,20.],adverse=[np.nan,-.1,0.]))
    assert a.select(q,"residual_reversal5").code.tolist()==["A","B"]
    with pytest.raises(ValueError,match="COHORT"):a.select(pd.concat([q,q]),"residual_reversal5")
