from datetime import datetime
import pytest
from krx_publication import KST
import nova_kiwoom_remaining_pilot as m
import nova_kiwoom_program_pilot as transport
from test_kiwoom_remaining_pilot import fixture

def test_429_transport_classified_without_reading_body():
    class Response:
        status_code=429
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def iter_content(self,*a,**k):pytest.fail("read rejected response")
    class Session:
        def post(self,*a,**k):return Response()
    with pytest.raises(ValueError,match="^HTTP_RATE_LIMITED$"):
        transport._transport(Session(),transport.PROGRAM_PATH,{},{})

@pytest.mark.parametrize("error,expected",[
    (ValueError("HTTP_RATE_LIMITED"),"HTTP_RATE_LIMITED"),
    (ValueError("HTTP_REJECTED"),"QUERY_OR_VALIDATION_FAILED"),
    (ValueError("PROVIDER_REJECTED"),"QUERY_OR_VALIDATION_FAILED"),
    (TimeoutError(),"QUERY_OR_VALIDATION_FAILED"),
])
def test_failed_depth_blocks_websocket_and_no_retry(monkeypatch,error,expected):
    _,e,o=fixture()
    n=datetime(2026,12,10,13,15,tzinfo=KST)
    e.update(NOVA_KIWOOM_REMAINING_DATE="2026-12-10",NOVA_KIWOOM_REMAINING_PHASE="intraday")
    monkeypatch.setattr(m,"issue_token",lambda *a:"fixture-token")
    calls=[]
    def fail(*args):calls.append("depth");raise error
    monkeypatch.setattr(m,"request",fail)
    monkeypatch.setattr(m,"websocket_sample",lambda *a:pytest.fail("unexpected websocket"))
    q=m.run(None,o,e,n,lambda *a:True,lambda *a:"digest")
    assert calls==["depth"] and q["rest_calls"]==1 and q["websocket_connections"]==0
    assert q["results"]==dict(depth=expected,trades="SKIPPED_PRIOR_QUERY_FAILED")
    assert q["provider_sequence_stopped"] and not q["orders_enabled"]

def test_daily_failed_investor_blocks_profile(monkeypatch):
    n,e,o=fixture()
    monkeypatch.setattr(m,"issue_token",lambda *a:"fixture-token")
    def fail(*a,**k):raise ValueError("HTTP_RATE_LIMITED")
    monkeypatch.setattr(m,"capture",fail)
    monkeypatch.setattr(m,"request",lambda *a:pytest.fail("unexpected second REST"))
    q=m.run(None,o,e,n,lambda *a:True,lambda *a:"digest")
    assert q["rest_calls"]==1 and q["websocket_connections"]==0
    assert q["results"]["profile"]=="SKIPPED_PRIOR_QUERY_FAILED"

def test_auth_429_blocks_all_quote_requests(monkeypatch):
    n,e,o=fixture()
    def fail(*a):raise ValueError("HTTP_RATE_LIMITED")
    monkeypatch.setattr(m,"issue_token",fail)
    q=m.run(None,o,e,n,lambda *a:True,lambda *a:pytest.fail("unexpected save"))
    assert q["state"]=="AUTH_RATE_LIMITED" and q["rest_calls"]==q["websocket_connections"]==0
