import pandas as pd
from nova_atr_annual_diagnosis import filters,boundary

def test_fixed_filters():
    assert filters(.05,0,0)==['base','atr_le_5pct','ret20_nonnegative','ema_slope_nonnegative','low_atr_ema_up']
    assert filters(.051,-.01,-.01)==['base']

def test_boundary_reason_no_future_fill():
    g=pd.DataFrame([dict(code='A',seq=0,close=100,shares=10)])
    row=dict(code='A',day='20260102',open=101,high=105,low=99,close=102,vol=100,delta=2,shares=11,cap=1122)
    raw=pd.DataFrame([row]).set_index(['code','day'])
    assert boundary(g,raw,['20260101'])=='DATASET_END'
    assert boundary(g,raw,['20260101','20260102'])=='SHARES_CHANGED'
    assert boundary(g,raw,['20260101','20260103'])=='NEXT_ROW_ABSENT'
    raw.loc[('A','20260102'),'shares']=10
    raw.loc[('A','20260102'),'cap']=1020
    raw.loc[('A','20260102'),'delta']=1
    assert boundary(g,raw,['20260101','20260102'])=='PRICE_LINK_BREAK'
    raw.loc[('A','20260102'),'vol']=0
    assert boundary(g,raw,['20260101','20260102'])=='INVALID_OR_ZERO_VOLUME'
