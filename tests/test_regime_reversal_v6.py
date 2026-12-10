import numpy as np
import pandas as pd
import nova_regime_reversal_v6 as m
def row(day,score,net=4,stress=3,mae=-1,status="resolved"):
    return dict(day=day,features=score,net=net,stress=stress,mae=mae,status=status)
def test_tiers_never_use_outcomes():
    a=row("20260105",(3,3,3),-5,-6,-8);b=row("20260105",(1,1,1),10,9,-1)
    top,other,u=m.tiers([a,b]);assert top==[a] and other==[b] and not u
    a["net"]=99;b["net"]=-99
    assert m.tiers([a,b])[0]==[a]
def test_ties_and_singletons():
    a=row("20260105",(1,1,1));b=dict(a)
    assert m.tiers([a,b])==([a,b],[],[])
    assert m.tiers([a])==([],[],[a])
def test_missing_feature_unranks_whole_day():
    a=row("20260105",(1,1,1));b=row("20260105",None)
    assert m.tiers([a,b])==([],[],[a,b])
def test_components_ignore_future_and_index_signal_day():
    days=[x.strftime("%Y%m%d") for x in pd.bdate_range("2026-01-05",periods=40)]
    c=np.linspace(100,105,40);g=pd.DataFrame(dict(day=days,close=c,high=c+1,low=c-1))
    idx=dict(zip(days,np.linspace(100,102,40)))
    a=m.components(g,25,idx)
    g.loc[26:,["close","high","low"]]=[999,1000,998]
    idx.update({d:9999 for d in days[25:]})
    assert m.components(g,25,idx)==a and a is not None
def test_partition_unknown_and_clean_retention():
    a=row("20260105",(3,3,3));b=row("20260105",(1,1,1),status="unknown",net=None,stress=None,mae=None)
    c=row("20260106",(2,2,2))
    q=m.describe([a,b,c])
    assert q["all"]["entries"]==3 and q["other"]["unknown"]==1 and q["unranked"]["entries"]==1
    assert q["priority_share_of_ranked_clean_pct"]==100 and q["priority_share_of_all_admitted_clean_pct"]==50
    assert q["paired_resolved_days"]==0 and q["equal_day_priority_minus_other_stress_pp"] is None
def test_equal_day_comparison():
    rows=[row("20260105",(3,3,3),stress=6),row("20260105",(1,1,1),stress=2),row("20260106",(3,3,3),stress=-3),row("20260106",(1,1,1),stress=-1)]
    q=m.describe(rows)
    assert q["paired_resolved_days"]==2 and q["equal_day_priority_minus_other_stress_pp"]==1
def test_no_data_never_authorizes():
    q=m.Audit({}).report([])
    assert len(q["annual_gates"])==8 and not any(x["annual_descriptive_gate"] for x in q["annual_gates"])
    assert q["ranking_authorized"] is False and q["new_execution_strategy"] is False

def test_strict_report_with_actual_numpy_outcome_scalars():
    import json
    a=row("20260105",(3,3,3),net=np.float64(4),stress=3.5,mae=np.float64(-1))
    b=row("20260105",(1,1,1),net=np.float64(-2),stress=-2.5,mae=np.float64(-6))
    c=row("20260106",(2,2,2),status="pending",net=None,stress=None,mae=None)
    q=m.describe([a,b,c])
    assert type(q["all"]["clean_count"]) is int and q["all"]["clean_count"]==1
    assert json.loads(json.dumps(q,allow_nan=False))==q

def test_replay_observer_numpy_report_serializes(monkeypatch):
    import json
    from collections import defaultdict
    days=[x.strftime("%Y%m%d") for x in pd.bdate_range("2026-01-05",periods=80)]
    g=pd.DataFrame(dict(day=days,code="000001",seq=np.arange(80),open=100.,close=105.,high=106.,low=99.,vol=100.))
    a=m.Audit({"KOSPI":dict.fromkeys(days,100.)})
    def mask(g,idx):
        q=pd.DataFrame(False,index=g.index,columns=m.RULES)
        q.loc[66,"down_failed_break"]=True
        return q,pd.Series("D",index=g.index),pd.Series(True,index=g.index)
    stats=defaultdict(m.v2.v1.blank)
    m.v2.replay(g,{}, "KOSPI",days,stats,{},mask_fn=mask,rules=m.RULES,targets=m.TARGETS,observer=a.observe)
    r=dict(market="KOSPI",period="2026",rule="down_failed_break",**m.v2.v1.summary(stats[("KOSPI","2026","down_failed_break")]))
    q=a.report([r])
    assert q["results"][0]["all"]["clean_count"]==1
    json.dumps(q,allow_nan=False)
