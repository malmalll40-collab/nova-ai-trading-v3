import numpy as np
import pandas as pd
import pytest
import nova_dual_signal_research as d

def fixture(n=180):
    c=10000+np.arange(n)*10+np.sin(np.arange(n))*100
    return pd.DataFrame(dict(close=c,open=c-15,high=c+100,low=c-115,vol=1e5+np.arange(n)*20,turnover=1e9))

def test_risk_prefix():
    a=fixture();b=a.copy();b.loc[151:,'close']*=1.1;b.loc[151:,'vol']*=5
    cols=d.RISK+['risk_ready']
    pd.testing.assert_frame_equal(d.risk_features(a).loc[:150,cols],d.risk_features(b).loc[:150,cols])

def test_unready_partition_and_retention():
    f=pd.DataFrame(dict(day=['20250102','20250103','20250106','20250107'],known=[True,True,True,False],unknown=[False,False,False,True],excluded=[False]*4,clean=[True,False,True,False],stress=[3.,-4.,4.,np.nan],mae=[-1.,-6.,-2.,np.nan],risk_ready=[True,True,False,True],risk_extension=[False,True,False,True],risk_pressure=[False,True,False,False],risk_expansion=[False]*4))
    r=d.compare(f,pd.Series(True,index=f.index))
    assert r['risk_unavailable']['signals']==1
    assert r['veto1']['kept']['known']==1 and r['veto1']['rejected']['signals']==2
    assert r['veto2']['kept']['unknown']==1
    assert r['veto1']['clean_retention_pct']==50
    assert r['veto2']['kept']['unknown_penalty']==pytest.approx(-48.5)

def test_risk_flags_ignore_future_outcome():
    a=fixture();a['net']=99;a['mae']=-100;a['stress']=-100
    b=a.drop(columns=['net','mae','stress'])
    cols=d.RISK+['risk_ready']
    pd.testing.assert_frame_equal(d.risk_features(a)[cols],d.risk_features(b)[cols])
