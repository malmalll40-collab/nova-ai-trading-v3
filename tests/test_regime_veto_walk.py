from itertools import product
import copy
import pytest
import nova_regime_veto_walk as w

def fixture():
    out={}
    for m,g,r,y,a in product(w.cd.MARKETS,('A','D','S'),w.RULES,w.YEARS,w.ARMS):
        base=a=='parent'
        out[m,g,r,y,a]=dict(known=100 if base else 80,unknown=0,excluded=0,clean=40 if base else 32,adverse=20 if base else 8,stress_sum=-100. if base else 80.,signal_days=30 if base else 25)
    return out

def test_selection_and_future_invariance():
    rows=fixture();before=w.choose(rows,'KOSPI','D','union',2024)
    assert before[0]=='veto1'
    for k in rows:
        if k[3]>=2024:rows[k]['stress_sum']=-2000.
    assert w.choose(rows,'KOSPI','D','union',2024)==before

def test_reject_loss_of_good_candidates():
    rows=fixture()
    for k,v in rows.items():
        if k[-1]!='parent':v['clean']=10
    assert all(x['arm']=='parent' for x in w.replay(rows))

def test_unknown_and_incomplete_grid():
    rows=fixture();a=rows['KOSPI','D','union',2023,'veto1'].copy();a['unknown']=2
    assert w.combine([a])['conservative']<0
    del rows['KOSPI','D','union',2023,'veto1']
    with pytest.raises(ValueError,match='GRID'):w.replay(rows)

def test_long_history_blocks_recent_improvement():
    rows=fixture()
    for k,v in rows.items():
        if k[-1]!='parent' and k[3]<2021:v['stress_sum']=-1000.
    choice,checks=w.choose(rows,'KOSPI','D','union',2024)
    assert choice=='parent' and checks['veto1'][0]['passed'] and not checks['veto1'][1]['passed']
