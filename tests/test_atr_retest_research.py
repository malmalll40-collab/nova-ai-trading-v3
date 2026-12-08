import numpy as np
from nova_atr_retest_research import setup,second_confirmation

def fixture():
    g=np.array([[100,101,99,100],[94,95,89,90],[90,94,89,93],[94,96,93,95],[94,95,91,92],[91,95,90,94],[95,97,94,96]],float)
    return g,np.array([50,30,40,45,39,46,48])
def test_retest_distinct_bar_and_confirmation_next_open():
    g,r=fixture();state,event=setup(g,r,0,1,90,5,115,85)
    assert state=='RETEST' and event==(2,4,91.25)
    assert second_confirmation(g,r,4,0,90,115,85)==('CONFIRMED',6)
def test_first_support_break_invalidates():
    g,r=fixture();g[1,2]=84
    assert setup(g,r,0,1,90,5,115,85)==('INVALID_BEFORE_REBOUND',None)
def test_target_before_retest_invalidates():
    g,r=fixture();g[3,1]=115
    assert setup(g,r,0,1,90,5,115,85)==('TARGET_BEFORE_RETEST',None)
def test_second_support_break_rejects_even_bullish():
    g,r=fixture();g[5,2]=84
    assert second_confirmation(g,r,4,0,90,115,85)==('INVALID_BEFORE_CONFIRM',None)
def test_unresolved_not_fabricated():
    g,r=fixture();assert setup(g[:4],r[:4],0,1,90,5,115,85)==('UNKNOWN_RETEST',None)
