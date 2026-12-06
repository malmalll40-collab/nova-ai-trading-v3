import pandas as pd
from research_energy_pro.recovery_confirmation import index_confirmation,confirmed
from research_energy_pro.regime_recovery import RULES

def test_index_confirmation_uses_only_prior_session():
    days=pd.bdate_range('2025-01-01',periods=10).strftime('%Y%m%d').tolist()
    idx=pd.DataFrame([dict(day=d,market=m,close=100+i) for m in ('KOSPI','KOSDAQ') for i,d in enumerate(days)])
    a=index_confirmation(idx,days)
    assert not a[a.day.eq(days[4])].index_recovering.any()
    assert a[a.day.eq(days[5])].index_recovering.all()
    idx.loc[idx.day.eq(days[-1]),'close']=1
    assert a.equals(index_confirmation(idx,days))

def test_confirmation_removes_only_existing_v1_candidates():
    q=pd.DataFrame(dict(code=['a','b','c'],index_recovering=[True,False,True],close_position=[.7,.9,.5],cmf_value=[.1,-.1,.2]))
    assert confirmed(q,RULES[0]).code.tolist()==['a','c']
    assert confirmed(q,RULES[1]).code.tolist()==['a']
