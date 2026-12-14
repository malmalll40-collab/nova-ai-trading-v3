import pandas as pd
import pytest
from nova_composite_diagnostics import blocks, distribution, evaluate

def sample():
    return pd.DataFrame(dict(seq=[1,1,3,6,11],day=list('aabcd'),known=True,
        excluded=False,unknown=False,net=[2.,-2.,40.,-10.,-10.],mae=[-1.,-3.,-2.,-11.,-11.],
        stress=[1.6,-2.4,39.,-10.4,-10.4],clean=[False,False,True,False,False]))

def test_settlement_drawdown_does_not_compound_overlapping_entries():
    q=distribution(sample(),sample().known)
    assert q["basket"]["rounds"]==3
    assert q["basket"]["settlement_mdd_pct"]==pytest.approx(-19)
    assert q["basket"]["consecutive_negative_baskets"]==2
    assert q["profit_factor"]==pytest.approx(42/22)
    assert q["median_net_pct"]==-2 and q['recall']==100

def test_missing_entry_outcome_invalidates_path_and_no_invented_zero():
    x=sample()
    x.loc[0,"known"]=False
    assert blocks(x) is None
    empty=distribution(x,x.seq<0)
    assert empty["mean_net_pct"] is empty["basket"] is empty["profit_factor"] is None
    with pytest.raises(ValueError,match='SCOPE'):
        evaluate([], {})
