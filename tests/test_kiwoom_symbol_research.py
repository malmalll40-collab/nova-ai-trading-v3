from datetime import date,datetime,timedelta
import hashlib,json
import pytest
from krx_publication import KST
import nova_kiwoom_symbol_research as m

NOW=datetime(2026,12,8,19,tzinfo=KST)
DAYS=[date(2026,12,d) for d in (1,2,3,4,7)]
MEMBERS={'000660.KS':{},'247540.KQ':{},'035420.KS':{}}

def test_all_symbol_selection_and_duplicate_or_wrong_market():
    assert m.select_symbols('000660.KS,247540.KQ',MEMBERS)==('000660.KS','247540.KQ')
    for s in ('000660.KQ','000660.KS,000660.KS','000660.KS,247540.KQ,035420.KS','000660','000660.KS,'):
        with pytest.raises(ValueError,match='SYMBOL_SCOPE'):m.select_symbols(s,MEMBERS)

def test_generic_requests_preserve_exact_public_api_scope():
    for s in MEMBERS:
        for kind in m.KINDS:
            path,api,body=m.request_spec(kind,s,DAYS,MEMBERS)
            assert body['stk_cd']==s[:6]
            assert api in ('ka10047','ka10059','ka90013','ka11081')
    assert m.request_spec('daily','247540.KQ',DAYS,MEMBERS)[2]['base_dt']=='20261207'
    with pytest.raises(ValueError,match='REQUEST_SCOPE'):m.request_spec('order','000660.KS',DAYS,MEMBERS)

def test_generic_strength_actual_parse_and_identity(monkeypatch):
    raw=json.dumps({'return_code':0,'cntr_str_daly':[{'dt':d.strftime('%Y%m%d'),'cntr_str':'101'} for d in DAYS]}).encode()
    def transport(s,p,b,h):
        assert b=={'stk_cd':'247540'} and h['api-id']=='ka10047'
        return raw,{}
    monkeypatch.setattr(m,'_transport',transport)
    q=m.capture(None,'tokenxxx','strength','247540.KQ',DAYS,MEMBERS,lambda:NOW,('keyxxx','secretxxx','tokenxxx'))
    assert q['symbol']=='247540.KQ' and q['latest_native_strength']=='101' and not q['signal_authorized']

def test_private_payload_rejected():
    with pytest.raises(ValueError,match='PRIVATE_FIELD'):m.check_private({'rows':[{'account_no':'123'}]},('keyxxx',),b'{}')
    with pytest.raises(ValueError,match='CREDENTIAL_ECHO'):m.check_private({'row':'keyxxx'},('keyxxx',),b'{}')

def test_immutable_projection_rejects_wrong_symbol_and_digest():
    s='247540.KQ'
    reports={k:dict(m.META,state='QUERY_OR_VALIDATION_FAILED',kind=k,symbol=s) for k in m.KINDS}
    body=json.dumps(reports).encode();row=(NOW.date(),DAYS[-1],hashlib.sha256(body).hexdigest(),body,NOW,NOW-timedelta(seconds=2))
    assert m.project(row,s,NOW)['integrity_verified']
    assert m.project(None,'000660.KS',NOW)['state']=='NO_EVIDENCE'
    with pytest.raises(ValueError,match='REPORT_IDENTITY'):m.project(row,'000660.KS',NOW)
    with pytest.raises(ValueError,match='REPORT_INTEGRITY'):m.project((*row[:2],'bad',*row[3:]),s,NOW)

def test_run_explicit_two_symbol_scope_and_one_token(monkeypatch):
    env=dict(NOVA_KIWOOM_UNIVERSE_DATE='2026-12-08',NOVA_KIWOOM_UNIVERSE_SYMBOLS='000660.KS,247540.KQ',NOVA_KIWOOM_REGISTERED_IP='ip',KIWOOM_APP_KEY='keyxxx',KIWOOM_APP_SECRET='secretxxx',DATABASE_URL='db')
    o=dict(status='OBSERVED',ipv4='ip',in_reported_ranges=True);calls=[]
    monkeypatch.setattr(m,'sessions',lambda now:DAYS)
    monkeypatch.setattr(m,'issue_token',lambda *a:'tokenxxx')
    monkeypatch.setattr(m,'archived_kis',lambda *a:None)
    monkeypatch.setattr(m,'capture',lambda s,t,k,sym,*a:(calls.append((sym,k)) or dict(state='TEST')))
    q=m.run(None,o,env,NOW,scope=lambda *a:MEMBERS,claim_once=lambda *a:True,save_once=lambda *a:'digest',clock=lambda:NOW,sleep=lambda *a:None)
    assert q['stored_symbols']==2 and q['quote_calls']==8 and q['token_calls']==1 and len(calls)==8
    assert m.run(None,o,env,NOW,scope=lambda *a:MEMBERS,claim_once=lambda *a:False)['state']=='ALREADY_CLAIMED'
    assert not q['orders_enabled']


def test_verified_archive_keeps_supported_codes_and_reconciles_total(monkeypatch):
    from forward_shadow import daily_archive,collector
    day='20261207'
    obj={'stk_bydd_trd':{'OutBlock_1':[{'ISU_CD':'000660'},{'ISU_CD':'00104K'}]},
         'ksq_bydd_trd':{'OutBlock_1':[{'ISU_CD':'247540'}]},
         'kospi_dd_trd':{},'kosdaq_dd_trd':{}}
    summary=dict(source='KRX_OFFICIAL',complete=True,day=day,market_counts={'KOSPI':2,'KOSDAQ':1},
                 sha256='a',response_sha256={},index_close={})
    monkeypatch.setattr(daily_archive,'verify',lambda *a:obj)
    monkeypatch.setattr(collector,'convert',lambda *a:(b'',summary))
    record=(b'x','digest',summary,3)
    assert set(m.archive_members(record,day))=={'000660.KS','247540.KQ'}
    obj['ksq_bydd_trd']['OutBlock_1'][0]['ISU_CD']='000660'
    with pytest.raises(ValueError,match='UNIVERSE_IDENTITY'):m.archive_members(record,day)
