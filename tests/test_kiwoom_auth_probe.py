from datetime import datetime
from krx_publication import KST
import nova_kiwoom_auth_probe as m

def test_probe_blocks_wrong_ip_and_duplicate_before_broker(monkeypatch):
    now=datetime(2026,12,7,22,tzinfo=KST)
    env=dict(NOVA_KIWOOM_AUTH_PROBE_DATE='2026-12-07',NOVA_KIWOOM_REGISTERED_IP='74.220.52.132',KIWOOM_APP_KEY='fixture',KIWOOM_APP_SECRET='fixture',DATABASE_URL='fixture')
    seen=[]
    monkeypatch.setattr(m,'issue_token',lambda *a:seen.append(a))
    assert m.run(None,dict(status='OBSERVED',ipv4='74.220.52.133',in_reported_ranges=True),env,now)['state']=='REGISTERED_IP_MISMATCH'
    assert m.run(None,dict(status='OBSERVED',ipv4='74.220.52.132',in_reported_ranges=True),env,now,lambda *a:False)['state']=='ALREADY_CLAIMED'
    assert not seen

def test_probe_single_auth_and_public_query_no_secrets_in_report(monkeypatch):
    now=datetime(2026,12,7,22,tzinfo=KST)
    env=dict(NOVA_KIWOOM_AUTH_PROBE_DATE='2026-12-07',NOVA_KIWOOM_REGISTERED_IP='74.220.52.132',KIWOOM_APP_KEY='fixturekey',KIWOOM_APP_SECRET='fixturesecret',DATABASE_URL='fixture')
    calls=[]
    def issue(*a):calls.append('token');return 'fixturetoken'
    def post(session,path,body,headers):
        assert path==m.PROGRAM_PATH and body['stk_cd']=='005930' and headers['api-id']=='ka90013'
        calls.append('public');return b'{}',dict(stk_daly_prm_trde_trnsn=[dict(dt='20261204')])
    monkeypatch.setattr(m,'issue_token',issue);monkeypatch.setattr(m,'post',post)
    q=m.run(None,dict(status='OBSERVED',ipv4='74.220.52.132',in_reported_ranges=True),env,now,lambda *a:True)
    assert calls==['token','public'] and q['authenticated'] and q['query_verified']
    assert not q['orders_enabled'] and not q['token_stored'] and 'fixture' not in str(q)
