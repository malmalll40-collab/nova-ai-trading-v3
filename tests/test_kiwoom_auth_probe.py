from datetime import date,datetime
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
    assert not q['native_quality_verified'] and not q['live_promotion_authorized']
    days=[date(2026,11,30),date(2026,12,1),date(2026,12,2),date(2026,12,3),date(2026,12,4)]
    monkeypatch.setattr(m,'plan',lambda *a:({},days))
    rows=[dict(dt=d.strftime('%Y%m%d'),prm_buy_qty='10',prm_sell_qty='8',prm_netprps_qty='2',stex_tp='1') for d in days]
    monkeypatch.setattr(m,'post',lambda *a:(b'{}',dict(stk_daly_prm_trde_trnsn=rows)))
    q=m.run(None,dict(status='OBSERVED',ipv4='74.220.52.132',in_reported_ranges=True),env,now,lambda *a:True)
    assert q['native_quality_verified'] and q['validated_sessions']==5 and not q['unit_scope_verified']
    assert not q['program_data_verified'] and not q['live_promotion_authorized']
    rows[-1]['prm_netprps_qty']='999'
    q=m.run(None,dict(status='OBSERVED',ipv4='74.220.52.132',in_reported_ranges=True),env,now,lambda *a:True)
    assert q['authenticated'] and q['query_verified'] and not q['native_quality_verified']
    assert q['native_quality_state']=='UNVERIFIED' and '999' not in str(q)


def test_daily_probe_requires_archive_pair_before_broker(monkeypatch):
    import nova_kiwoom_crosscheck_archive_input as a
    now=datetime(2026,12,8,22,tzinfo=KST)
    env=dict(NOVA_KIWOOM_AUTH_PROBE_DATE='2026-12-08',NOVA_KIWOOM_AUTH_PROBE_MODE='daily',NOVA_KIWOOM_REGISTERED_IP='74.220.52.132',KIWOOM_APP_KEY='fixture',KIWOOM_APP_SECRET='fixture',DATABASE_URL='fixture')
    observed=dict(status='OBSERVED',ipv4='74.220.52.132',in_reported_ranges=True)
    monkeypatch.setattr(a,'run',lambda *a,**k:({},dict(state='KRX_MISSING')))
    seen=[]
    monkeypatch.setattr(m,'issue_token',lambda *a:seen.append('token'))
    q=m.run(None,observed,env,now,lambda *a:seen.append('claim'))
    assert q['state']=='DAILY_ARCHIVE_NOT_READY' and not seen

def test_daily_probe_compares_once_without_scope_promotion(monkeypatch):
    import nova_kiwoom_crosscheck_archive_input as a
    now=datetime(2026,12,8,22,tzinfo=KST)
    env=dict(NOVA_KIWOOM_AUTH_PROBE_DATE='2026-12-08',NOVA_KIWOOM_AUTH_PROBE_MODE='daily',NOVA_KIWOOM_REGISTERED_IP='74.220.52.132',KIWOOM_APP_KEY='fixture',KIWOOM_APP_SECRET='fixture',DATABASE_URL='fixture')
    observed=dict(status='OBSERVED',ipv4='74.220.52.132',in_reported_ranges=True)
    bar=dict(open=100,high=110,low=90,close=105,volume=1000)
    monkeypatch.setattr(a,'run',lambda *a,**k:({'KRX':bar,'KIS':dict(bar,volume=990)},dict(state='PAIR_RESEARCH_ONLY',mismatch_fields=['volume'])))
    calls=[]
    def token(*a):calls.append('token');return 'fixturetoken'
    def post(session,path,body,headers):
        assert path==m.DAILY_PATH and body==dict(stk_cd='005930',base_dt='20261204',upd_stkpc_tp='0')
        assert headers['api-id']=='ka11081' and headers['cont-yn']=='N'
        calls.append('daily')
        return b'{}',dict(return_code=0,stk_cd='005930',result_list=[dict(dt='20261204',open_pric='100',high_pric='110',low_pric='90',cur_prc='105',trde_qty='1000')])
    monkeypatch.setattr(m,'issue_token',token);monkeypatch.setattr(m,'post',post)
    q=m.run(None,observed,env,now,lambda *a:True)
    assert calls==['token','daily'] and q['state']=='DAILY_RESEARCH_READBACK'
    assert q['mismatch_fields']=={'KRX':[],'KIS':['volume']}
    assert not q['all_scopes_verified'] and not q['live_promotion_authorized']
    assert not q['orders_enabled'] and not q['token_stored']
    q=m.run(None,observed,env,now,lambda *a:False)
    assert q['state']=='ALREADY_CLAIMED' and calls==['token','daily']


def test_explicit_extra_strength_preserves_daily_claim_and_requires_store(monkeypatch):
    import nova_kiwoom_strength_pilot as strength
    import nova_kiwoom_evidence_bundle as evidence
    import nova_kiwoom_native_evidence_store as store
    now=datetime(2026,12,8,18,tzinfo=KST)
    env=dict(NOVA_KIWOOM_AUTH_PROBE_DATE='2026-12-08',NOVA_KIWOOM_EXTRA_STRENGTH_DATE='2026-12-08',NOVA_KIWOOM_AUTH_PROBE_MODE='strength',NOVA_KIWOOM_NATIVE_EVIDENCE_ENABLED='1',NOVA_KIWOOM_REGISTERED_IP='fixture-ip',KIWOOM_APP_KEY='fixturekey',KIWOOM_APP_SECRET='fixturesecret',DATABASE_URL='fixture')
    obs=dict(status='OBSERVED',ipv4='fixture-ip',in_reported_ranges=True)
    monkeypatch.setattr(strength,'plan',lambda *a:None)
    calls=[]
    def extra(*a):calls.append('extra');return calls.count('extra')==1
    def ordinary(*a):raise AssertionError('ordinary claim must not be changed')
    monkeypatch.setattr(m,'issue_token',lambda *a:calls.append('token') or 'fixturetoken')
    monkeypatch.setattr(evidence,'capture',lambda *a,**k:calls.append('strength') or {'report':{'asof':'2026-12-07','sessions':5}})
    def persist(*a,**k):
        assert k['supplemental'] is True
        calls.append('store')
        return dict(evidence_stored=True)
    monkeypatch.setattr(store,'persist',persist)
    assert m.run(None,obs,dict(env,NOVA_KIWOOM_NATIVE_EVIDENCE_ENABLED='0'),now,ordinary,extra)['state']=='EXTRA_SCOPE_REJECTED'
    assert m.run(None,obs,dict(env,NOVA_KIWOOM_AUTH_PROBE_MODE='program'),now,ordinary,extra)['state']=='EXTRA_SCOPE_REJECTED'
    assert not calls
    q=m.run(None,obs,env,now,ordinary,extra)
    assert q['state']=='NATIVE_EVIDENCE_RESEARCH_READBACK' and q['evidence_stored'] and q['supplemental_strength']
    assert calls==['extra','token','strength','store']
    assert m.run(None,obs,env,now,ordinary,extra)['state']=='EXTRA_ALREADY_CLAIMED_OR_UNAVAILABLE'
    assert calls==['extra','token','strength','store','extra']

def test_extra_strength_rejects_other_date_or_ip(monkeypatch):
    now=datetime(2026,12,9,18,tzinfo=KST)
    env=dict(NOVA_KIWOOM_AUTH_PROBE_DATE='2026-12-09',NOVA_KIWOOM_EXTRA_STRENGTH_DATE='2026-12-09',NOVA_KIWOOM_AUTH_PROBE_MODE='strength',NOVA_KIWOOM_NATIVE_EVIDENCE_ENABLED='1',NOVA_KIWOOM_REGISTERED_IP='fixture-ip',KIWOOM_APP_KEY='fixture',KIWOOM_APP_SECRET='fixture',DATABASE_URL='fixture')
    obs=dict(status='OBSERVED',ipv4='fixture-ip',in_reported_ranges=True)
    def forbidden(*a):raise AssertionError('must not claim')
    assert m.run(None,obs,env,now,forbidden,forbidden)['state']=='EXTRA_SCOPE_REJECTED'
    assert m.run(None,dict(obs,ipv4='other'),env,now,forbidden,forbidden)['state']=='REGISTERED_IP_MISMATCH'
