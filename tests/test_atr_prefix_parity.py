import numpy as np
import pandas as pd
from nova_atr_forward_contract import features
from nova_atr_prefix_parity import inspect

def test_reference_prefix_recomputed_at_touch_and_expected_signal(monkeypatch):
    from nova_atr_prefix_parity import c
    n=147
    g=pd.DataFrame(dict(day=[str(i) for i in range(n)],open=[100.]*n,high=[102.]*n,low=[98.]*n,close=[100.]*n,vol=[100.]*n))
    g.loc[145,['open','low','close']]=[90,89,91]
    g.loc[146,['open','low','close']]=[91,90,93]
    atr=np.full(n,5.);rsi=np.full(n,50.);rsi[145]=30;rsi[146]=40
    monkeypatch.setattr(c,'features',lambda g:(atr[:len(g)],rsi[:len(g)],np.ones(len(g)),np.ones(len(g))))
    bar=g[['open','high','low','close','vol']].to_numpy(float)
    touch,observations=inspect(g,144,c.features(g),bar)
    assert touch==145
    assert [(k,e,sorted(x['rule'] for x in got)) for k,e,got in observations]==[(145,[],[]),(146,['R1_RET20'],['R1_RET20'])]
