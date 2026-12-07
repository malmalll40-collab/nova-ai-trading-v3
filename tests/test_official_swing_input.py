import pandas as pd
import pytest
from nova_official_swing_input import validate,old_rows,WINDOW
SYMBOL='000660.KS'
DAYS=[x.date().isoformat() for x in pd.bdate_range(end='2026-12-04',periods=WINDOW)]
def rows():
    return [dict(symbol=SYMBOL,day=d,Open=100,High=110,Low=90,Close=100,Volume=1000,shares=1000,delta=0) for d in DAYS]
def test_official_input_contiguous_only():
    frame=validate(rows(),DAYS,SYMBOL)
    assert len(frame)==WINDOW and frame.iloc[-1].Close==100 and list(frame.columns)==['Open','High','Low','Close','Volume']
@pytest.mark.parametrize('field,value',[('shares',2000),('delta',1),('Volume',0),('symbol','005930.KS'),('High',1)])
def test_official_input_rejects_basis_break(field,value):
    r=rows();r[-1][field]=value
    with pytest.raises(ValueError):validate(r,DAYS,SYMBOL)
def test_official_input_rejects_gap():
    with pytest.raises(ValueError):validate(rows()[:-1],DAYS,SYMBOL)
