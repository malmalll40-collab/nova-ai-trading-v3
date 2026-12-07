from datetime import date,datetime,timedelta
import json
import pytest
from krx_publication import KST
import nova_kiwoom_evidence_bundle as m
from nova_kiwoom_program_pilot import PROGRAM_PATH,INVESTOR_PATH

DAYS=[date(2026,11,30),date(2026,12,1),date(2026,12,2),date(2026,12,3),date(2026,12,4)]
NOW=datetime(2026,12,8,7,30,tzinfo=KST)
SYMBOL='005930.KS'

@pytest.fixture(autouse=True)
def plans(monkeypatch):
    for kind in ('strength','investor'):
        old=m.ADAPTERS[kind]
        def plan(symbol,now,kind=kind):
            if symbol!=SYMBOL:raise ValueError('SYMBOL')
            body={'stk_cd':'005930'}
            if kind=='investor':body.update(dt='20261204',amt_qty_tp='2',trde_tp='0',unit_tp='1')
            return body,DAYS
        monkeypatch.setitem(m.ADAPTERS,kind,(plan,*old[1:]))

def raw(kind):
    rows=[{'dt':d.strftime('%Y%m%d'),'cntr_str':str(100+i)} for i,d in enumerate(DAYS)]
    if kind=='investor':
        rows=[{'dt':d.strftime('%Y%m%d'),'frgnr_invsr':'3','orgn':'5','ind_invsr':'-8'} for d in DAYS]
    return json.dumps({'return_code':0,('cntr_str_daly' if kind=='strength' else 'stk_invsr_orgn'):rows}).encode()

def bundle(kind,finish=NOW):
    return m.normalized(kind,SYMBOL,finish-timedelta(seconds=1),finish,raw(kind))

def test_reparse_and_digest_reconciliation():
    b=bundle('strength')
    assert m.verify(b,cutoff=NOW)['symbol']==SYMBOL
    with pytest.raises(ValueError,match='DIGEST'):m.verify(dict(b,response_sha256='0'*64),cutoff=NOW)
    report=dict(b['report'],signal_authorized=True)
    with pytest.raises(ValueError,match='BUNDLE_RECONCILIATION'):m.verify(dict(b,report=report),cutoff=NOW)
    with pytest.raises(ValueError,match='DUPLICATE_JSON_KEY'):m.decode(b'{"return_code":0,"return_code":0}')

def test_not_yet_observed_cannot_enter_aligned_features():
    a=bundle('strength');b=bundle('investor',NOW+timedelta(seconds=3))
    with pytest.raises(ValueError,match='NOT_YET_OBSERVED'):m.align_bundles(a,b,cutoff=NOW)
    q=m.align_bundles(a,b,cutoff=NOW+timedelta(seconds=3))
    assert q['first_usable_observed_at']==b['observed_at']
    assert not q['independent_provenance_verified'] and not q['historical_availability_verified']
    assert not q['signal_authorized']

def test_one_query_capture_and_no_credentials(monkeypatch):
    calls=[]
    def post(session,path,body,headers):
        calls.append((path,body,headers))
        return raw('strength'),{}
    monkeypatch.setattr(m,'post',post)
    clocks=iter([NOW,NOW+timedelta(seconds=1)])
    b=m.capture(None,'test-token-123',kind='strength',symbol=SYMBOL,clock=lambda:next(clocks))
    assert len(calls)==1 and calls[0][0]==PROGRAM_PATH
    assert 'test-token-123' not in json.dumps(b)
    monkeypatch.setattr(m,'post',lambda *a:(b'{"echo":"test-token-123"}',{}))
    with pytest.raises(ValueError,match='UNEXPECTED_CREDENTIAL'):
        m.capture(None,'test-token-123',kind='strength',symbol=SYMBOL,clock=lambda:NOW)

def test_exclusive_private_save(tmp_path):
    b=bundle('investor');p=tmp_path/'evidence.json'
    m.save(p,b,cutoff=NOW)
    assert json.loads(p.read_bytes())==b
    with pytest.raises(FileExistsError):m.save(p,b,cutoff=NOW)

def test_capture_cannot_cross_publication_window(monkeypatch):
    old=m.ADAPTERS['strength']
    def plan(symbol,now):
        body,days=old[0](symbol,now)
        if now>=NOW:body=dict(body,changed=True)
        return body,days
    monkeypatch.setitem(m.ADAPTERS,'strength',(plan,*old[1:]))
    with pytest.raises(ValueError,match='PUBLICATION_BOUNDARY'):bundle('strength')
