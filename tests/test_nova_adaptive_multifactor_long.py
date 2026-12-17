import numpy as np
import pandas as pd
import pytest
import nova_adaptive_multifactor_long as m
import nova_adaptive_multifactor_v1 as v1

def test_training_windows_are_mature_and_expanding():
    rows=pd.DataFrame(dict(seq=range(1000),net=1.,stress=.5))
    for w in (120,480,None):
        q=m.training(rows,800,w)
        assert q.seq.max()==794
        assert len(q)==(w if w is not None else 795)
    changed=rows.copy()
    changed.loc[changed.seq+v1.HORIZON>=800,"net"]=999.
    pd.testing.assert_frame_equal(m.training(rows,800,None),m.training(changed,800,None))

def test_missing_annual_fails_preflight(tmp_path):
    with pytest.raises(ValueError,match="ANNUAL_MISSING_2016"):
        m.verify_inputs(tmp_path,tmp_path/"recent.zip",tmp_path/"index.csv")

def test_mismatched_annual_fails_preflight(tmp_path):
    (tmp_path/"NOVA_KRX_2016.zip").write_bytes(b"wrong")
    with pytest.raises(ValueError,match="ANNUAL_HASH_2016"):
        m.verify_inputs(tmp_path,tmp_path/"recent.zip",tmp_path/"index.csv")

def test_matched_windows_and_safe_output():
    days=pd.bdate_range("2020-01-01",periods=760).strftime("%Y%m%d").tolist()
    rows=[]
    for market in v1.MARKETS:
        for i,day in enumerate(days):
            for j in range(6):
                f={k:((i*7+j*13+n*3)%23-11)/50 for n,k in enumerate(v1.FEATURES)}
                f["atr_ratio"]=.03
                rows.append(dict(f,market=market,day=day,seq=i,code=str(j),regime="S",
                    net=2*f["ret20"]+j*.1,stress=2*f["ret20"]+j*.1-.4))
    result=m.evaluate(pd.DataFrame(rows),days)
    assert all(x["opportunities"]==360 for x in result["results"]["ALL/ALL"].values())
    assert result["results"]["ALL/ALL"]["cash"]["trades"]==0
    assert result["approval"]=="HOLD" and not result["signal_authorized"]
    assert not result["native_nova_comparison_verified"]
    fits={x["arm"]:x["train_days"] for x in result["fit_coverage"][:3]}
    assert fits["short120"]==120 and fits["medium480"]==480 and fits["expanding"]>480
