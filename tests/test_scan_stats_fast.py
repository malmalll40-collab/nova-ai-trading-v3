import time
import numpy as np
import pandas as pd
import pytest
from engine import Config,feature_frame,vote_row,WARMUP
from signal_stats import signal_performance
from nova_scan_stats_fast import signal_performance_fast,technical_buy_matrix

def fixture(n,seed,mode="스윙"):
    r=np.random.default_rng(seed)
    c=100*np.exp(np.cumsum(r.normal(.0004,.025,n)))
    o=c*np.exp(r.normal(0,.006,n))
    d=pd.DataFrame(dict(Open=o,Close=c,High=np.maximum(c,o)*1.012,Low=np.minimum(c,o)*.988,Volume=r.integers(1,100000,n)),index=pd.date_range("2023-01-01",periods=n,freq="D" if mode=="스윙" else "5min"))
    return feature_frame(d,mode)

@pytest.mark.parametrize("n,seed",[(120,1),(250,2),(600,3),(729,4)])
def test_complete_result_parity_and_timing(n,seed):
    f=fixture(n,seed);cfg=Config.for_mode("스윙")
    a=time.perf_counter();old=signal_performance(f,cfg);b=time.perf_counter()
    new=signal_performance_fast(f,cfg);c=time.perf_counter()
    assert new==old
    print(f"SCAN_STATS_OFFLINE n={n} legacy={b-a:.6f} fast={c-b:.6f}")

def test_threshold_and_nonfinite_parity():
    f=fixture(250,5);cfg=Config.for_mode("스윙")
    i=f.index[80:85];f.loc[i,"ret5"]=[.012,np.nextafter(.012,1),np.nan,np.inf,-np.inf]
    f.loc[i,"ret20"]=[.035,np.nextafter(.035,1),np.nan,np.inf,-np.inf]
    f.loc[i,"rsi"]=[53,73,73.00001,np.nan,82]
    f.loc[i,"vol_ratio"]=[1.4,1.40001,np.nan,np.inf,0]
    f.loc[i,"ret1"]=[.003,.0021,.01,.01,.01]
    matrix=technical_buy_matrix(f)
    for j in range(WARMUP-1,len(f)):
        _,votes,_,_=vote_row(f.iloc[j],cfg.mode,cfg)
        assert matrix[j].tolist()==[v.direction==1 for v in votes[:10]]
    assert signal_performance_fast(f,cfg)==signal_performance(f,cfg)

def test_intraday_fallback_and_missing_columns():
    f=fixture(250,6,"5분");cfg=Config.for_mode("5분")
    assert signal_performance_fast(f,cfg)==signal_performance(f,cfg)
    assert technical_buy_matrix(f.drop(columns=["ema12"])) is None


def test_sixty_symbol_batch_parity_and_timing():
    # Same feature inputs for both paths. Synthetic data only, no provider calls.
    frames=[fixture(729,1000+i) for i in range(60)]
    cfg=Config.for_mode("스윙")
    a=time.perf_counter()
    old=[signal_performance(f,cfg) for f in frames]
    b=time.perf_counter()
    new=[signal_performance_fast(f,cfg) for f in frames]
    c=time.perf_counter()
    assert new==old
    print(f"SCAN_STATS_BATCH_OFFLINE symbols=60 bars=729 legacy={b-a:.6f} fast={c-b:.6f}")
