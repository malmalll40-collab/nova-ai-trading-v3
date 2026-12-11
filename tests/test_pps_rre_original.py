import json
import pandas as pd
import pytest
import nova_pps_rre_original as m

def test_routing():
    p={"atr_pps"}
    assert m.routed(p,False,"A")==p|{"hybrid_or","hybrid_and"}
    assert m.routed(p,False,"S")==p|{"hybrid_or"}
    assert m.routed(p,True,"S")==p|{"rre_union","hybrid_or","hybrid_and"}
    assert m.routed(p,False,"D")==p
    assert m.routed(p,False,"V")==p
def test_outcome_cost_and_unknown():
    f=pd.DataFrame([dict(day="20261201",code="000001",market="KOSPI",net_pct=4.,stress_pct=3.,mae_pct=-2.)]).set_index(["day","code"])
    a=m.outcome(f,("KOSPI","20261201","000001"))
    assert a[1]=="resolved" and a[2]==3 and a[3]<3
    assert m.outcome(f,("KOSDAQ","20261201","000001"))[1]=="unknown"
    assert m.outcome(f,("KOSPI","20261201","000002"))[1]=="unknown"
def test_original_selection_before_panel_filter(monkeypatch):
    d=["20261201"]+["2026120"+str(i) for i in range(2,7)]
    base=pd.DataFrame([dict(day=d[0],code="000001",core=True,range_ratio=1.),dict(day=d[0],code="000002",core=True,range_ratio=1.)])
    def select(day,rows):
        assert [r["code"] for r in rows]==["000001","000002"]
        return dict(atr=["000002"],energy=[],pro=[])
    monkeypatch.setattr(m,"select",select)
    f=pd.DataFrame([dict(day=d[0],code=c,market="KOSPI",p20=.8,p120=.5,atr_pct=.02,vr=1.2,dist_atr=.5,peer_rs=.8) for c in ("000001","000002")]).set_index(["day","code"])
    h,missing=m.pps_hits(base,f,d)
    assert h=={("KOSPI",d[0],"000002"):{"atr_pps"}} and sum(missing.values())==0
def test_full_source_not_subject_to_common_cooldown():
    days=[d.strftime("%Y%m%d") for d in pd.bdate_range("2026-01-05",periods=12)]
    h={("KOSPI",d,"000001"):{"atr_pps"} for d in days[:7]}
    h[("KOSPI",days[0],"000002")]={"atr_pps"}
    f=pd.DataFrame(columns=["day","code","market","net_pct","stress_pct","mae_pct"]).set_index(["day","code"])
    full,common,over=m.gather(h,set(),f,days,{"KOSPI":{"000001"}},{"KOSPI":dict.fromkeys(days,"A")})
    k=("KOSPI","2026","A","atr_pps")
    assert len(full[k])==8 and len(common[k])==2
    assert over[("KOSPI","2026","A","pps_atr_hits")]==7
def test_regime_lags_current_index():
    days=[d.strftime("%Y%m%d") for d in pd.bdate_range("2026-01-05",periods=50)]
    idx=pd.DataFrame([dict(market=mkt,day=d,close=100*(1.01 if mkt=="KOSPI" else .99)**i) for mkt in m.MARKETS for i,d in enumerate(days)])
    a=m.regimes(idx,days)
    assert a["KOSPI"][days[-1]]=="A" and a["KOSDAQ"][days[-1]]=="D"
    idx.loc[idx.day.eq(days[-1]),"close"]=99999
    assert a==m.regimes(idx,days)
def test_no_sample_and_missing_are_distinct():
    q=m.summary([("20261201","unknown",None,None,None)],[])
    assert q["unknown"]==1 and q["win_pct"] is None and q["clean_pct"] is None
    assert m.summary([],[])["entries"]==0
    json.dumps(q,allow_nan=False)
def test_no_production_activation():
    assert m.POLICY["orders_enabled"] is False and m.POLICY["signal_authorized"] is False
    assert m.POLICY["independent_holdout"] is False
