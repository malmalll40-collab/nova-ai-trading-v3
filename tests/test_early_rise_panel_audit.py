import pandas as pd
import numpy as np
import pytest
import nova_early_rise_panel_audit as a

def frame():
    n=90;c=100+np.arange(n)*.1+np.sin(np.arange(n))
    return pd.DataFrame(dict(day=pd.date_range("2024-01-01",periods=n).strftime("%Y%m%d"),code="X",seq=np.arange(n),close=c,open=c-.1,high=c+1,low=c-1,value=100000.))

def test_future_outcomes_do_not_change_rank_features():
    g=frame();idx=dict(zip(g.day,100+np.arange(len(g))*.02))
    p=a.features(g.iloc[:80],idx);q=a.features(g,idx)
    cols=["ret5","ret20","relative20","vol20","turnover_log","safe"]
    pd.testing.assert_frame_equal(p[cols],q.loc[p.index,cols])
    assert p.stress.tail(5).isna().all()

def test_selection_unknown_not_replaced():
    q=pd.DataFrame(dict(day=["20240101"]*3,code=["A","B","C"],ret5=[.01]*3,ret20=[.02]*3,relative20=[.03,.02,.01],vol20=[.01]*3,turnover_log=[3.,2.,1.],stress=[np.nan,2.,20.],adverse=[np.nan,-.1,0.]))
    assert a.select(q,"early_rise").code.tolist()==["A","B"]
    r=next(x for x in a.evaluate(q) if x["rule"]=="early_rise" and x["period"]=="all")
    assert (r["events"],r["resolved"],r["unknown"],r["adverse"])==(2,1,1,1)
    assert r["unknown_minus100_pct"]==-49.

def test_duplicate_rejected_and_fixed_threshold():
    q=pd.DataFrame(dict(day=["20240101"]*2,code=["A","B"],ret5=[.04,.03],ret20=[.02]*2,relative20=[.03]*2,vol20=[.01]*2,turnover_log=[3.,2.]))
    assert a.select(q,"early_rise").code.tolist()==["B"]
    with pytest.raises(ValueError,match="COHORT"):a.select(pd.concat([q,q]),"liquidity")
