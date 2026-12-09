import numpy as np
from nova_atr_retest_filters import flags

def test_all_three():
    g=np.array([[90,94,88,91,100],[92,98,91,96,100],[92,94,90,92,79],[100,200,1,150,1000]],float)
    assert all(flags(g,0,1,2,5,90).values())

def test_no_future_data():
    g=np.array([[90,94,88,91,100],[92,98,91,96,100],[92,94,90,92,79],[100,200,1,150,1000]],float)
    q=flags(g,0,1,2,5,90);g[3]=[1,1,1,1,1]
    assert q==flags(g,0,1,2,5,90)==flags(g[:3],0,1,2,5,90)

def test_quiet_not_enough():
    g=np.array([[90,94,88,91,100],[92,98,91,93,100],[92,94,88,92,79]],float)
    q=flags(g,0,1,2,5,90)
    assert q['quiet'] and not q['strength'] and not q['higher_low'] and not q['all_three']
