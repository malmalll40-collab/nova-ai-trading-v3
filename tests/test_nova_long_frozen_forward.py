import json
import numpy as np
import pandas as pd
import pytest
import nova_adaptive_multifactor_v1 as v1
import nova_long_frozen_forward as f

def test_frozen_manifest_and_tamper(tmp_path):
    q,h=f.manifest()
    assert len(h)==64 and q["first_decision"]=="20261221"
    p=tmp_path/"manifest.json"
    p.write_text(json.dumps(q))
    with pytest.raises(ValueError,match="FROZEN_MANIFEST_CHANGED"): f.manifest(p)

def test_panel_digest_order_invariant_and_scope():
    p={m:[str(i).zfill(6) for i in range(100)] for m in v1.MARKETS}
    assert f.panel_digest(p)==f.panel_digest({m:list(reversed(x)) for m,x in p.items()})
    with pytest.raises(ValueError,match="PANEL_MEMBERS"): f.panel_digest({m:x[:-1] for m,x in p.items()})

def test_selector_outcome_independent_and_down_only():
    q=pd.DataFrame([dict(code=c,**{k:.02 for k in v1.FEATURES}) for c in ("000002","000001")])
    model=dict(center=[0]*11,scale=[1]*11,beta=[0]*11,prob=[0]*11,intercept=2.,prior=.8)
    a=f.select_market(q,model,"D")
    assert a["expanding_down_only"]=="000001" and a["momentum20"]=="000001"
    q["net"]=[100,-100];q["stress"]=[-100,100]
    assert f.select_market(q,model,"D")==a
    assert f.select_market(q,model,"V")["expanding_down_only"] is None
    assert all(x is None for x in f.select_market(q.iloc[:0],model,"D").values())

def test_draft_no_symbols_and_deadline():
    selections={m:dict(regime="D",eligible=1,picks={a:None if a=="cash" else "000001" for a in f.ARMS}) for m in v1.MARKETS}
    args=(selections,"20261221","20261222","2026-12-22T09:00:00+09:00","2026-12-22T08:30:00+09:00","a"*64,b"k"*32,1,["20261221","20261222"])
    q=f.draft(*args)
    assert q["state"]=="LONG_FORWARD_PREOPEN_DRAFT" and "000001" not in json.dumps(q)
    assert not q["signal_authorized"] and not q["external_provenance_verified"]
    with pytest.raises(ValueError,match="PREOPEN"): f.draft(*args[:4],"2026-12-22T09:00:00+09:00",*args[5:])
