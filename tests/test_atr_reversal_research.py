import numpy as np
from nova_atr_reversal_research import outcome

def test_same_bar_stop_first():
    assert outcome(np.array([[100,130,85,110]]),0,100,90,120)==(.9,'STOP',False)
def test_gap_stop_actual_open():
    assert outcome(np.array([[82,86,80,85]]),0,100,90,120)==(.82,'STOP',False)
def test_intraday_limit_does_not_capture_previous_high():
    assert outcome(np.array([[110,130,99,105]]),0,100,90,120,intraday=True) is None
def test_split_gap_midpoint():
    assert outcome(np.array([[125,130,80,90]]),0,100,90,120,mid=110)==(1.15,'TARGET',True)
def test_unknown_not_zero():
    assert outcome(np.array([[100,105,95,100]]),0,100,90,120) is None
