from datetime import datetime
from krx_publication import KST
import nova_kiwoom_remaining_pilot as m

def test_daily_and_intraday_expiry():
    assert m.eligible('daily',datetime(2026,12,8,19,tzinfo=KST))
    assert not m.eligible('daily',datetime(2026,12,9,19,tzinfo=KST))
    assert not m.eligible('intraday',datetime(2026,12,9,16,tzinfo=KST))

def fixture():
    return datetime(2026,12,8,19,tzinfo=KST),dict(NOVA_KIWOOM_REMAINING_DATE='2026-12-08',NOVA_KIWOOM_REMAINING_PHASE='daily',NOVA_KIWOOM_REGISTERED_IP='fixture',KIWOOM_APP_KEY='key',KIWOOM_APP_SECRET='secret',DATABASE_URL='db'),dict(status='OBSERVED',ipv4='fixture',in_reported_ranges=True)

def test_duplicate_and_ip_fail_before_auth(monkeypatch):
    n,e,o=fixture()
    monkeypatch.setattr(m,'issue_token',lambda *a:(_ for _ in ()).throw(AssertionError('no token')))
    assert m.run(None,{**o,'ipv4':'wrong'},e,n)['state']=='REGISTERED_IP_MISMATCH'
    assert m.run(None,o,e,n,lambda *a:False)['state']=='ALREADY_CLAIMED'

def test_daily_bounded_calls_and_no_order(monkeypatch):
    n,e,o=fixture();calls=[]
    monkeypatch.setattr(m,'issue_token',lambda *a:'token')
    monkeypatch.setattr(m,'capture',lambda *a,**k:dict(response_sha256='a',response_bytes=1))
    monkeypatch.setattr(m,'verify',lambda *a,**k:dict(state='INVESTOR_OK'))
    monkeypatch.setattr(m,'request',lambda s,t,k:dict(state='SCREEN_EMPTY'))
    monkeypatch.setattr(m.clock,'sleep',lambda *a:None)
    def save(*a):calls.append(a[3]);return 'digest'
    q=m.run(None,o,e,n,lambda *a:True,save)
    assert q['rest_calls']==2 and q['token_calls']==1 and q['websocket_connections']==0
    assert q['stored'] and not q['orders_enabled'] and q['results']['profile']=='SCREEN_EMPTY'

def test_profile_and_depth_strict_request_guard():
    import pytest
    from nova_kiwoom_program_pilot import post,INVESTOR_PATH,PROGRAM_PATH
    for path,api,body in [(INVESTOR_PATH,'ka10025',{}),(PROGRAM_PATH,'ka10004',{'stk_cd':'000660'})]:
        with pytest.raises(ValueError,match='REQUEST_SCOPE'):
            post(None,path,body,{'api-id':api,'cont-yn':'N','next-key':''})
