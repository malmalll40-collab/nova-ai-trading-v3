from contextlib import contextmanager
from datetime import datetime
from types import SimpleNamespace
import json
import nova_paper_kis_https_book as m

NOW=datetime.fromisoformat("2026-12-10T13:15:00+09:00")
CLIENT=SimpleNamespace(key="fixture-key",secret="fixture-secret",token="fixture-token")
def payload():
    o={}
    for prefix,price in (("bidp",10000),("askp",10100)):
        for i in range(1,11):
            o[prefix+str(i)]=str(price if i==1 else 0)
            o[prefix+"_rsqn"+str(i)]=str(50 if i==1 else 0)
    return dict(rt_cd="0",output1=o)
class Gate:
    def __init__(self,enabled=True,permit=True):self.enabled=enabled;self.permit=permit;self.calls=0
    def shared_gate_installed(self):return self.enabled
    @contextmanager
    def research_attempt(self,proof,*,pre_dispatch):
        if not self.permit or not pre_dispatch():raise ValueError("blocked")
        self.calls+=1;yield
    def failure(self):pass
class Response:
    status_code=200
    def __enter__(self):return self
    def __exit__(self,*a):pass
    def iter_content(self,*a):yield json.dumps(payload()).encode()
class Session:
    def __enter__(self):return self
    def __exit__(self,*a):pass
    def get(self,url,**kw):
        assert url==m.HOST+m.PATH and kw["headers"]["tr_id"]==m.TR
        assert kw["params"]=={"FID_COND_MRKT_DIV_CODE":"J","FID_INPUT_ISCD":"005930"}
        assert kw["allow_redirects"] is False and kw["stream"] is True
        return Response()
def test_book_decode_never_authorizes_units_or_execution():
    q=m.decode(payload(),"005930")
    assert q["state"]=="KIS_HTTPS_NATIVE_BOOK_UNVERIFIED" and q["bid_levels"]==1
    assert not q["quantity_shares_verified"] and not q["source_verified"] and not q["execution_authorized"]
def test_malformed_crossed_and_missing_book():
    p=payload();p["output1"]["bidp1"]="10200"
    assert m.decode(p,"005930")["state"]=="BOOK_LAYOUT_BLOCKED"
    assert m.decode(dict(rt_cd="0"),"005930")["state"]=="BOOK_MISSING"
def test_disabled_wrong_symbol_and_no_shared_gate_never_call():
    def forbidden():raise AssertionError("network")
    assert m.observe(CLIENT,None,"005930",session_factory=forbidden)["state"]=="DISABLED"
    assert m.observe(CLIENT,None,"000660",enabled=True,session_factory=forbidden)["provider_calls"]==0
    assert m.observe(CLIENT,None,"005930",enabled=True,clock=lambda:NOW,telemetry=Gate(False),session_factory=forbidden)["state"]=="SHARED_QUOTA_GATE_MISSING"
def test_single_attempt_and_no_credential_disclosure():
    gate=Gate()
    q=m.observe(CLIENT,object(),"005930",enabled=True,clock=lambda:NOW,telemetry=gate,session_factory=Session)
    assert q["state"]=="KIS_HTTPS_NATIVE_BOOK_UNVERIFIED" and q["provider_calls"]==gate.calls==1
    assert "fixture-token" not in str(q) and not q["orders_enabled"]
def test_denied_gate_and_missing_token():
    q=m.observe(CLIENT,None,"005930",enabled=True,clock=lambda:NOW,telemetry=Gate(permit=False),session_factory=Session)
    assert q["provider_calls"]==0 and q["state"]=="OBSERVATION_BLOCKED_OR_FAILED"
    q=m.observe(SimpleNamespace(),None,"005930",enabled=True,clock=lambda:NOW,telemetry=Gate(),session_factory=Session)
    assert q["state"]=="EXISTING_TOKEN_REQUIRED" and q["provider_calls"]==0
