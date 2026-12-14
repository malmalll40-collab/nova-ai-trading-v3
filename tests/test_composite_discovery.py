import numpy as np
import pandas as pd
import pytest
import nova_composite_discovery as c

def fixture(n=180):
    close=10000+np.arange(n)*10+np.sin(np.arange(n))*100
    o=close-15
    return pd.DataFrame(dict(close=close,open=o,high=close+100,low=o-100,vol=1e5+np.arange(n)*20,turnover=1e9))

def test_prefix_invariance():
    a=fixture();b=a.copy();b.loc[151:,'close']*=1.1;b.loc[151:,'vol']*=5
    fa=c.features(a);fb=c.features(b)
    cols=['ret5','ret20','mid','highpos','volume','compress','wick','floor','reclaim','breakout','bull','safe']
    pd.testing.assert_frame_equal(fa.loc[:150,cols],fb.loc[:150,cols])

def test_known_outcome_and_unknown_tail():
    a=fixture();f=c.features(a)
    assert f.net.iloc[130]==pytest.approx(100*(a.close.iloc[135]*.997/(a.open.iloc[131]*1.003)-1))
    assert f.stress.iloc[130] < f.net.iloc[130]
    assert f[['net','stress','mae']].tail(5).isna().all().all()

def test_composite_masks_do_not_consume_outcomes():
    a=c.features(fixture());a['strength']=True;b=a.copy();b[['net','stress','mae']]=999
    for name,mask in c.masks(a).items():pd.testing.assert_series_equal(mask,c.masks(b)[name])

def test_unknown_penalty_and_recall():
    a=pd.DataFrame(dict(known=[True,False,True],unknown=[False,True,False],excluded=[False]*3,clean=[True,False,True],stress=[2.,np.nan,4.]))
    r=c.stats(a,pd.Series([True,True,False]));assert r['known']==1 and r['unknown']==1 and r['recall']==50 and r['unknown_penalty']==-49

def test_bad_archive_hash(tmp_path):
    (tmp_path/'NOVA_KRX_2016.zip').write_bytes(b'bad')
    with pytest.raises(ValueError,match='archive hash'):c.load(tmp_path,'unused')
