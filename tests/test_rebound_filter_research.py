import numpy as np
import pandas as pd
import nova_rebound_filter_research as m

def fixture():
    days=pd.bdate_range('2024-01-01',periods=10).strftime('%Y%m%d').tolist()
    f=pd.DataFrame([dict(day=d,code=str(i),seq=j,seg=i,ret20=float(i),vr=1.3 if i%2==0 else .9,
        ready=True,net=4.,stress=3.7,mae=-1.,base=True)
        for i in range(16) for j,d in enumerate(days)])
    return f,days

def test_matched_rebound_filter_paths():
    f,d=fixture();q=m.compare(f,{x:'R' for x in d})
    assert q['eligible']==160 and q['clean']==160
    assert q['methods']['base']['entries']==32
    assert q['methods']['rs']['entries']==16
    assert q['methods']['volume']['entries']==16
    assert q['methods']['both']['entries']==8
    assert q['methods']['both']['captured']==40

def test_unknown_peer_and_nonrebound_excluded():
    f,d=fixture()
    assert m.compare(f[f.code!='0'],{x:'R' for x in d})['eligible']==0
    q=m.compare(f,{x:'B' for x in d})
    assert q['eligible']==0 and q['methods']['base']['mean'] is None

def test_feature_prefix_no_future_signal_leakage():
    n=180;c=pd.Series(np.linspace(100.,150.,n))
    g=pd.DataFrame(dict(close=c,open=c,high=c+1,low=c-1,vol=1000.))
    a=m.features(g);b=m.features(g.iloc[:160])
    pd.testing.assert_frame_equal(a[['base','ret20','vr','ready']].iloc[:160],b[['base','ret20','vr','ready']])
    assert b.net.tail(5).isna().all()
