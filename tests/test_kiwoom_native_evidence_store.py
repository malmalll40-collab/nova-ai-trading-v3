from datetime import date,datetime,timedelta
import json
import pytest
from krx_publication import KST
import nova_kiwoom_evidence_bundle as b
import nova_kiwoom_native_evidence_store as s
import nova_kiwoom_auth_probe as probe
import nova_kiwoom_strength_pilot as strength

NOW=datetime(2026,12,9,8,5,tzinfo=KST)
DAYS=[date(2026,12,d) for d in (2,3,4,7,8)]
CREDENTIALS=('fixture-app-key','fixture-secret-key','fixture-token')
@pytest.fixture
def evidence(monkeypatch):
    old=b.ADAPTERS['strength']
    monkeypatch.setitem(b.ADAPTERS,'strength',(lambda *a:({'stk_cd':'005930'},DAYS),*old[1:]))
    def make(extra=None,symbol='005930.KS'):
        payload={'return_code':0,'cntr_str_daly':[{'dt':d.strftime('%Y%m%d'),'cntr_str':'100'} for d in DAYS]}
        payload.update(extra or {})
        return b.normalized('strength',symbol,NOW-timedelta(seconds=2),NOW,json.dumps(payload).encode())
    return make

def test_prepare_validates_raw_and_private_fields(evidence):
    valid=evidence()
    observed,body,digest=s.prepare(valid,now=NOW,credentials=CREDENTIALS)
    assert observed==NOW and len(digest)==64 and json.loads(body)==valid
    for extra in ({'note':CREDENTIALS[2]},{'nested':{'access_token':'other'}},{'account_no':'hidden'}):
        with pytest.raises(ValueError):s.prepare(evidence(extra),now=NOW,credentials=CREDENTIALS)
    with pytest.raises(ValueError,match='PILOT_SCOPE'):s.prepare(evidence(symbol='000660.KS'),now=NOW,credentials=CREDENTIALS)
    with pytest.raises(ValueError,match='PILOT_SCOPE'):s.prepare(valid,now=NOW+timedelta(seconds=121),credentials=CREDENTIALS)

def test_opt_in_single_claim_query_and_storage(monkeypatch):
    env=dict(NOVA_KIWOOM_AUTH_PROBE_DATE='2026-12-09',NOVA_KIWOOM_AUTH_PROBE_MODE='strength',
             NOVA_KIWOOM_NATIVE_EVIDENCE_ENABLED='1',NOVA_KIWOOM_REGISTERED_IP='192.0.2.1',
             KIWOOM_APP_KEY=CREDENTIALS[0],KIWOOM_APP_SECRET=CREDENTIALS[1],DATABASE_URL='fixture-dsn')
    observed=dict(status='OBSERVED',ipv4='192.0.2.1',in_reported_ranges=True)
    calls=[]
    monkeypatch.setattr(strength,'plan',lambda *a:({},DAYS))
    monkeypatch.setattr(probe,'issue_token',lambda *a:(calls.append('token') or CREDENTIALS[2]))
    monkeypatch.setattr(b,'capture',lambda *a,**kw:(calls.append('capture') or {'report':{'asof':'2026-12-08','sessions':5}}))
    def persist(*a,**kw):
        assert kw['credentials']==CREDENTIALS
        calls.append('store')
        return {'evidence_stored':True,'evidence_sha256':'f'*64,'signal_authorized':False}
    monkeypatch.setattr(s,'persist',persist)
    q=probe.run(None,observed,env,NOW,lambda *a:True)
    assert q['state']=='NATIVE_EVIDENCE_RESEARCH_READBACK' and q['evidence_stored']
    assert calls==['token','capture','store'] and q['quote_calls']==1
    assert not q['orders_enabled'] and not q['live_promotion_authorized']
    assert all(secret not in str(q) for secret in CREDENTIALS)
    assert probe.run(None,observed,env,NOW,lambda *a:False)['state']=='ALREADY_CLAIMED'
    assert calls==['token','capture','store']
    def bad(*a,**kw):raise ValueError('fixture private failure')
    monkeypatch.setattr(s,'persist',bad)
    q=probe.run(None,observed,env,NOW,lambda *a:True)
    assert q['state']=='NATIVE_EVIDENCE_STORE_UNCONFIRMED' and q['query_verified'] and not q['evidence_stored']
    assert 'fixture' not in str(q)
