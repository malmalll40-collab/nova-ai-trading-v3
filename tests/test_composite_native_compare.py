import pandas as pd
import numpy as np
import nova_composite_native_compare as c

def test_native_readiness_uses_original_bounds():
    f=pd.DataFrame(dict(p20=[.8,.8,.8],p120=[.5,.5,1.1],atr_pct=[.03,.03,.03],vr=[1.,1.,1.],dist_atr=[.2,.2,.2],peer_rs=[.8,np.nan,.8]))
    assert c.ready_features(f).tolist()==[True,False,False]

def test_common_scope_and_unknown_outcome():
    days=pd.bdate_range("2025-01-01",periods=10).strftime("%Y%m%d").tolist()
    f=pd.DataFrame(dict(day=[days[0],days[1],days[2],days[9]],code=["000001"]*4,seq=[0,1,2,9],safe=[True]*4,net=[4.,np.nan,4.,np.nan],stress=[3.5,np.nan,3.5,np.nan],mae=[-1.,np.nan,-1.,np.nan]))
    keys=set(zip(f.day,f.code))
    ready=keys-{(days[2],"000001")}
    a,q=c.common_rows(f,keys,ready,days,dict.fromkeys(days,"D"))
    assert q==dict(composite_safe=4,common=3,unavailable_native=1,known=1,unknown=1,excluded=1)
    assert a.clean.sum()==1

def test_native_hits_are_exact_market_day_code():
    f=pd.DataFrame(dict(day=["20250102","20250103"],code=["000001","000001"]))
    a=c.native_masks(f,"KOSPI",{("20250102","000001")},{("KOSDAQ","20250102","000001"):{"atr_pps"},("KOSPI","20250103","000001"):{"atr_pps"}},{("KOSPI","20250102","000001")})
    assert a["historical_core_scope"].tolist()==[True,False]
    assert a["atr_pps"].tolist()==[False,True]
    assert a["rre_union"].tolist()==[True,False]
