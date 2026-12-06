from datetime import timedelta
from types import SimpleNamespace
from contextlib import contextmanager
import pytest
import nova_sector_program_pilot as p
import nova_sector_program_transport as t
from nova_v579_admission import QuotaEvidence,ResearchBlocked,valid_request
from tests.test_sector_program_pilot import DAYS,ASOF,NOW,index_payload,program_payload

SCOPE=dict(symbol='000660.KS',market='KOSPI',sector_code='1234',asof=ASOF)


class Harness:
    def __init__(self,monkeypatch,gate=True,proof=True):
        monkeypatch.setattr(p,'get_krx_session_dates',lambda *a:DAYS)
        self.now=NOW;self.gate=gate;self.proof=proof;self.calls=[];self.pauses=[];self.fail=False;self.before=None
        self.kis=SimpleNamespace(BASE='https://example.invalid',key='fake',secret='fake',token='fake',session=SimpleNamespace(get=self.get))
    def clock(self):return self.now
    def pause(self,s):self.pauses.append(s);self.now+=timedelta(seconds=s)
    def evidence(self):return QuotaEvidence(self.now,3,True,True) if self.proof else object()
    def shared_gate_installed(self):return self.gate
    @contextmanager
    def research_attempt(self,proof,*,pre_dispatch):
        assert isinstance(proof,QuotaEvidence)
        if self.before:self.before()
        if pre_dispatch() is not True:raise ResearchBlocked('WINDOW_CLOSED')
        yield
    def failure(self):pass
    def get(self,url,**kw):
        self.calls.append((url,kw))
        if self.fail:return SimpleNamespace(status_code=429)
        payload=index_payload(kw['params']['FID_INPUT_ISCD']) if url.endswith(p.INDEX_PATH) else program_payload()
        return SimpleNamespace(status_code=200,json=lambda:{'rt_cd':'0',**payload})
    def adapter(self):return t.SectorProgramTransport(self.kis,self,self.evidence,**SCOPE,clock=self.clock,pause=self.pause)

def test_three_exact_calls_existing_history_allowlist_unchanged(monkeypatch):
    h=Harness(monkeypatch)
    r=t.guarded_capture(h.kis,h,h.evidence,**SCOPE,clock=h.clock,pause=h.pause)
    assert len(h.calls)==3 and h.pauses==[2.1,2.1]
    assert r['body']['result']['research_only'] and not r['body']['result']['live_promotion_authorized']
    _,plan=p.request_plan(**SCOPE,now=NOW)
    assert not valid_request(*plan[-1])
    assert all(x[1]['timeout']==3.0 and x[1]['allow_redirects'] is False for x in h.calls)

def test_no_shared_gate_or_independent_proof_no_calls(monkeypatch):
    for gate,proof in ((False,True),(True,False)):
        h=Harness(monkeypatch,gate=gate,proof=proof);a=h.adapter()
        _,plan=p.request_plan(**SCOPE,now=NOW)
        with pytest.raises(ResearchBlocked):a.get(*plan[0])
        assert not h.calls

def test_wrong_scope_and_no_resume(monkeypatch):
    h=Harness(monkeypatch);a=h.adapter();_,plan=p.request_plan(**SCOPE,now=NOW)
    path,tr,params=plan[0]
    with pytest.raises(ResearchBlocked):a.get(path,tr,dict(params,FID_INPUT_ISCD='4321'))
    with pytest.raises(ResearchBlocked):a.get(*plan[0])
    assert not h.calls

def test_recheck_after_reservation(monkeypatch):
    h=Harness(monkeypatch);a=h.adapter();_,plan=p.request_plan(**SCOPE,now=NOW)
    h.before=lambda:setattr(h,'now',NOW+timedelta(seconds=61))
    with pytest.raises(ResearchBlocked):a.get(*plan[0])
    assert not h.calls

def test_provider_429_no_retry(monkeypatch):
    h=Harness(monkeypatch);a=h.adapter();_,plan=p.request_plan(**SCOPE,now=NOW)
    h.fail=True
    with pytest.raises(ResearchBlocked,match='429'):a.get(*plan[0])
    with pytest.raises(ResearchBlocked):a.get(*plan[0])
    assert len(h.calls)==1
