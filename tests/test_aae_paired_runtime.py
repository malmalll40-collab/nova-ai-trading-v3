import pandas as pd
from research_energy_pro import paired_runtime_review as r

def test_runtime_review_uses_common_scope_and_discloses_reference_mismatch(monkeypatch):
    monkeypatch.setattr(r,'FIRST','20260101')
    monkeypatch.setattr(r,'LAST','20260102')
    monkeypatch.setattr(r,'SESSIONS',2)
    days=['20260101','20260102','20260105','20260106','20260107','20260108','20260109']
    rows=pd.DataFrame([dict(day='20260101',lane='atr',pps=False,net_pct=1.,stress_pct=.7),
                       dict(day='20260101',lane='atr',pps=True,net_pct=None,stress_pct=None),
                       dict(day='20260101',lane='energy',pps=False,net_pct=1.,stress_pct=.7),
                       dict(day='20260109',lane='atr',pps=False,net_pct=100.,stress_pct=100.)])
    q=r.assess(rows,days,'fixture')
    assert q['state']=='REVIEW_REFERENCE_MISMATCH' and q['results']['atr']['known']==1
    assert q['results']['energy']['paired_mean_delta_pp']==12.5
    assert not q['full_reference_path_identity_verified'] and not q['live_promotion_authorized']
