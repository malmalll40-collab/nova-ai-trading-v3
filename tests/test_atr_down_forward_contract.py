import numpy as np
import pandas as pd
import pytest
import nova_atr_down_forward_contract as d
import nova_atr_forward_contract as base

DOWN=[100.]*20+[96.]
SIDE=[100.]*20+[97.]

def sample(monkeypatch):
    n=149
    g=pd.DataFrame(dict(day=[str(i) for i in range(n)],open=[100.]*n,high=[102.]*n,
        low=[98.]*n,close=[100.]*n,vol=[100.]*n))
    g.loc[145:148,["open","high","low","close"]]=[
        [90,94,89,91],[91,97,90,96],[96,97,91,92],[92,97,91,96]]
    rsi=np.full(n,50.);rsi[145:149]=[30,40,35,45]
    monkeypatch.setattr(base,"features",lambda p:(np.full(len(p),5.),rsi[:len(p)],np.full(len(p),-0.1),np.full(len(p),-0.1)))
    return g

def test_down_threshold_and_missing_index():
    assert d.is_down(DOWN) and not d.is_down(SIDE)
    with pytest.raises(ValueError,match="INDEX_HISTORY"):
        d.is_down(DOWN[:-1])
    with pytest.raises(ValueError,match="INDEX_HISTORY"):
        d.is_down([100.]*20+[float("nan")])

def test_first_confirm_and_second_confirm_are_separate(monkeypatch):
    g=sample(monkeypatch)
    assert [r["rule"] for r in d.candidates(g.iloc[:147],144,DOWN,DOWN)]==[d.RULES[0]]
    assert d.candidates(g.iloc[:148],144,DOWN,DOWN)==[]
    q=d.candidates(g,144,DOWN,DOWN)
    assert [r["rule"] for r in q]==list(d.RULES[1:])
    assert all(r["original_stop"]==90 and r["new_stop"]==85 and r["target"]==115 for r in q)

def test_entry_regime_gate_and_parent_unchanged(monkeypatch):
    g=sample(monkeypatch)
    assert [r["rule"] for r in d.candidates(g,144,DOWN,SIDE)]==[d.RULES[1]]
    assert d.candidates(g,144,SIDE,DOWN)==[]
    assert d.POLICY_SHA==base.digest(d.POLICY)
    assert d.POLICY_SHA!=base.POLICY_SHA and not d.POLICY["signal_authorized"]
