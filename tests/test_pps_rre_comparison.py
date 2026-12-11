import json
import numpy as np
import pandas as pd
import nova_pps_rre_comparison as m
from research_energy_pro.pps import flags

def test_pps_flags_equal_original_for_ready_rows():
    q=pd.DataFrame([dict(p20=.8,p120=.55,atr_pct=.03,vr=1.2,dist_atr=.5,peer_rs=.8),
        dict(p20=.8,p120=.95,atr_pct=.03,vr=1.2,dist_atr=.5,peer_rs=.8),
        dict(p20=2/3,p120=2/3,atr_pct=.03,vr=1.2,dist_atr=.5,peer_rs=.7),
        dict(p20=.8,p120=1/3,atr_pct=.03,vr=1.2,dist_atr=.5,peer_rs=.8)])
    ready,mid,core=m.pps_conditions(q)
    for i,r in q.iterrows():
        f=flags(r.to_dict());assert ready.iloc[i] and bool(mid.iloc[i])==f["selected_pps"] and bool(core.iloc[i])==f["core_pps"]
def test_missing_rank_blocks_all_policies():
    q=pd.DataFrame([dict(p20=.8,p120=.55,atr_pct=.03,vr=1.2,dist_atr=.5,peer_rs=np.nan)])
    ready,mid,core=m.pps_conditions(q)
    out=m.route(pd.Series(["D"]),mid,core,pd.Series([True]),ready)
    assert not out.any().any()
def test_regime_routing_and_union_intersection():
    state=pd.Series(["A","D","S","S","S","V","U"])
    mid=pd.Series([True,True,True,False,True,True,True]);rre=pd.Series([True,False,False,True,True,True,True])
    q=m.route(state,mid,mid,rre,pd.Series(True,index=state.index))
    assert q.regime_union.tolist()==[True,False,True,True,True,False,False]
    assert q.regime_intersection.tolist()==[True,False,False,False,True,False,False]
    assert q.rre_union.tolist()==[False,False,False,True,True,False,False]
def test_all_policies_share_ready_universe():
    state=pd.Series(["A","D","S"]);x=pd.Series([True]*3)
    assert not m.route(state,x,x,x,pd.Series([False]*3)).any().any()
def test_panel_removes_outcome_columns(monkeypatch):
    from nova_atr_reversal_research import NAMES
    f=pd.DataFrame([["20261201","000001",10,11,9,10,100,0,1000,10000]],columns=NAMES)
    def panel(raw,days):
        assert raw.market.tolist()==["KOSPI"] and raw.BAS_DD.tolist()==days
        return pd.DataFrame([dict(market="KOSPI",day=days[0],code="000001",**dict.fromkeys(m.KEYS,1.),net_pct=999,stress_pct=999,mae_pct=-999)])
    monkeypatch.setattr(m,"feature_panel",panel)
    q=m.pps_panel({"KOSPI":f},["20261201"])
    assert list(q.columns)==list(m.KEYS)
def test_replay_common_denominator_cooldown_and_strict_json(monkeypatch):
    from collections import defaultdict
    days=[d.strftime("%Y%m%d") for d in pd.bdate_range("2026-01-05",periods=80)]
    g=pd.DataFrame(dict(day=days,code="000001",seq=np.arange(80),open=100.,close=105.,low=99.))
    def masks(g,idx,market,lookup):
        safe=pd.Series(False,index=g.index);safe.iloc[66:73]=True
        state=pd.Series("S",index=g.index);q=pd.DataFrame(False,index=g.index,columns=m.RULES)
        q.loc[66:72,"pps_position_proxy"]=True;q.loc[66:72,"regime_union"]=True
        return q,state,safe,safe
    monkeypatch.setattr(m,"masks",masks)
    stats=defaultdict(m.v2.v1.blank);rows=defaultdict(list);coverage=defaultdict(lambda:[0,0])
    m.replay(g,{},"KOSPI",days,None,stats,rows,{},coverage)
    k=("KOSPI","2026","S","pps_position_proxy")
    assert stats[k]["eligible"]==7 and stats[k]["entries"]==2 and stats[k]["resolved"]==2
    assert stats[("KOSPI","2026","S","rre_union")]["eligible"]==7
    assert coverage[("KOSPI","2026","S")]==[7,7]
    json.dumps(m.v4.describe(rows[k],rows[k]),allow_nan=False)
def test_policy_is_proxy_only():
    assert m.POLICY["pps_selector_reproduced"] is False and m.POLICY["independent_holdout"] is False
    assert m.POLICY["signal_authorized"] is False and m.POLICY["orders_enabled"] is False
