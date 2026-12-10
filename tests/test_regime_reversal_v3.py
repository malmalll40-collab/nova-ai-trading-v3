import numpy as np
import pandas as pd
from collections import defaultdict
import nova_regime_reversal_v3 as m

def fixture():
    days=[d.strftime("%Y%m%d") for d in pd.bdate_range("2026-01-05",periods=100)]
    g=pd.DataFrame(dict(day=days,code="000001",seq=np.arange(100),
        open=100.,high=101.,low=99.,close=100.,vol=100.,delta=0.,shares=1000.,cap=100000.))
    return g,days,dict(zip(days,np.linspace(120,90,100)))

def test_down_confirmation_is_not_backdated_and_union_dedup():
    g,days,idx=fixture()
    g.loc[97,["open","high","low","close","vol"]]=[99,103,97,102,200]
    g.loc[98,["open","high","low","close","vol"]]=[102,105,100,104,120]
    q,state,safe=m.masks(g,idx)
    assert q.down_failed_break.iloc[97] and not q.down_confirmed_break.iloc[97]
    assert q.down_confirmed_break.iloc[98]
    assert q.down_union.equals(q.down_reclaim_control|q.down_failed_break|q.down_confirmed_break)
    assert not q.loc[state.ne("D"),"down_union"].any()

def test_side_retest_needs_prior_release_and_union():
    g,days,idx=fixture();idx={d:100. for d in days}
    g.loc[97,["open","high","low","close","vol"]]=[100,104,99,103,200]
    g.loc[98,["open","high","low","close","vol"]]=[102,104,101,103.5,100]
    q,state,safe=m.masks(g,idx)
    assert q.side_release_control.iloc[97] and not q.side_retest.iloc[97]
    assert q.side_retest.iloc[98]
    assert q.side_union.equals(q.side_release_control|q.side_retest|q.side_support_reclaim)

def test_v3_masks_ignore_future_data():
    g,days,idx=fixture()
    a=m.masks(g.iloc[:90],{d:idx[d] for d in days[:90]})[0]
    g.loc[90:,["open","high","low","close","vol"]]=[300,310,290,300,9999]
    idx.update({d:9999. for d in days[90:]})
    pd.testing.assert_frame_equal(a,m.masks(g,idx)[0].iloc[:90])

def test_union_entries_use_single_cooldown_and_matched_denominator(monkeypatch):
    g,days,idx=fixture()
    def fake(x,y):
        q=pd.DataFrame(False,index=x.index,columns=m.RULES)
        q.loc[80:82,["down_reclaim_control","down_failed_break","down_union"]]=True
        return q,pd.Series("D",index=x.index),pd.Series(True,index=x.index)
    stats=defaultdict(m.v2.v1.blank)
    m.v2.replay(g,idx,"KOSPI",days,stats,{},mask_fn=fake,rules=m.RULES,targets=m.TARGETS)
    q=stats[("KOSPI","historical_review","down_union")]
    b=stats[("KOSPI","historical_review","down_reclaim_control")]
    assert q["signals"]==3 and q["entries"]==1 and q["resolved"]==1
    assert q["eligible"]==b["eligible"] and q["clean_opportunities"]==b["clean_opportunities"]
