import numpy as np
import pandas as pd
import nova_signal_evolution_batch as a

def frame(n=90):
    x=np.arange(n);c=100+x*.1+np.sin(x)
    return pd.DataFrame(dict(day=pd.date_range("2024-01-01",periods=n).strftime("%Y%m%d"),code="X",seq=x,close=c,open=c-.1,high=c+1,low=c-1,vol=1000.))

def test_prefix_and_regimes():
    g=frame();idx=dict(zip(g.day,100+np.arange(len(g))*.01))
    p,s,_,_=a.features(g.iloc[:80],idx);q,t,_,_=a.features(g,idx)
    pd.testing.assert_frame_equal(p,q.iloc[:80])
    pd.testing.assert_series_equal(s,t.iloc[:80])
    assert not q.iloc[:65].any().any()

def test_limit_no_touch_fill_and_unknown():
    g=frame(8);g.loc[1,["open","low","high","close"]]=[101,99.5,102,100]
    assert a.outcome(g,0,1,"S","limit_half_atr")==("no_fill",None)
    g.loc[1,"low"]=99
    assert a.outcome(g,0,1,"S","limit_half_atr")[0]=="resolved"
    assert a.outcome(g,3,1,"S","next_open")==("unknown",None)

def test_same_bar_stop_first_and_gap():
    g=frame(8);g.loc[1,["open","low","high","close"]]=[100,97,104,100]
    assert abs(a.outcome(g,0,1,"S","atr_2_3")[1]-100*(98*.997/(100*1.003)-1))<1e-9
    g.loc[1,["low","high"]]=[99,101];g.loc[2,["open","low","high","close"]]=[95,94,96,95]
    assert abs(a.outcome(g,0,1,"S","atr_2_3")[1]-100*(95*.997/(100*1.003)-1))<1e-9

def test_formation_gate_no_review_leakage():
    rows=[]
    for rule in ("breakout","down_reclaim"):
        for i in range(130):
            rows.append(dict(code="X",day=str(i),seq=i,rule=rule,regime="D" if i%2 else "S",policy="next_open",status="resolved",net=2. if rule=="down_reclaim" else -1.))
    q=a.summarize(rows,[],80)
    assert q["formation_choice"]=="down_reclaim" and q["choice_review"]["events"]==50
    for row in rows:
        if row["seq"]>=80:row["net"]=-99.
    p=a.summarize(rows,[],80)
    assert p["formation_choice"]==q["formation_choice"]
    assert p["choice_review"]["mean_pct"]==-99.

def test_unknown_denominator_and_empty_discovery():
    z=pd.DataFrame(dict(status=["resolved","unknown","no_fill"],net=[3.,None,None]))
    assert a.metrics(z)["conservative_per_event_pct"]==-97/3
    q=a.summarize([],[],80)
    assert q["formation_choice"] is None and not q["signal_authorized"]

def test_fixed_event_cohort(monkeypatch):
    g=frame(80);idx=dict(zip(g.day,g.close))
    def forced(g,idx):
        m=pd.DataFrame(False,index=g.index,columns=a.RULES)
        m.loc[65:,"breakout"]=True
        return m,pd.Series("S",index=g.index),pd.Series(1.,index=g.index),m.breakout
    monkeypatch.setattr(a,"features",forced)
    rows,opp=a.events(g,idx,{})
    q=a.summarize(rows,opp,70)
    allrows=[r for r in q["metrics"] if r["phase"]=="all" and r["regime"]=="all"]
    assert len(allrows)==5 and all(r["events"]==3 for r in allrows)
    assert all(r["unknown"]==1 for r in allrows)
