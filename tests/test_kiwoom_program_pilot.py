from datetime import date,datetime
from types import SimpleNamespace
import json
import pytest
import nova_kiwoom_program_pilot as m
from krx_publication import KST
DAYS=['20261127','20261130','20261201','20261202','20261203']
NOW=datetime(2026,12,7,7,tzinfo=KST)
ASOF=date.fromisoformat(DAYS[-1])
TOKEN='synthetic-token-12345'
def payload():
    return {'return_code':0,'stk_daly_prm_trde_trnsn':[dict(dt=d,prm_buy_qty='120',prm_sell_qty='100',prm_netprps_qty='20',stex_tp='KRX') for d in DAYS]}
class Resp:
    status_code=200
    def __init__(self,body):self.raw=json.dumps(body).encode()
    def __enter__(self):return self
    def __exit__(self,*a):pass
    def iter_content(self,**kw):yield self.raw
class Session:
    def __init__(self,body=None):self.calls=[];self.body=body or payload()
    def post(self,url,**kw):self.calls.append((url,kw));return Resp(self.body)
@pytest.fixture(autouse=True)
def calendar(monkeypatch):
    monkeypatch.setattr(m,'get_krx_session_dates',lambda *a:[date.fromisoformat(x) for x in DAYS+['20261204','20261207']])
def capture(s):return m.capture(s,TOKEN,symbol='000660.KS',asof=ASOF,clock=lambda:NOW)
def test_exact_single_quote_no_orders():
    s=Session();r=capture(s);url,kw=s.calls[0]
    assert len(s.calls)==1 and url==m.BASE_URL+m.PROGRAM_PATH
    assert kw['json']=={'stk_cd':'000660','amt_qty_tp':'2','date':'20261203'}
    assert kw['headers']['api-id']=='ka90013' and kw['allow_redirects'] is False
    assert r['report']['positive_native_net_days']==5 and not r['report']['program_data_verified']
    assert not r['report']['orders_enabled'] and TOKEN not in json.dumps(r)
def test_bad_date_rejected_before_request():
    s=Session()
    with pytest.raises(ValueError):m.capture(s,TOKEN,symbol='000660.KS',asof=date(2026,12,4),clock=lambda:NOW)
    assert not s.calls
def test_native_accounting_and_mixed_exchange_rejected():
    for k,v in [('prm_netprps_qty','21'),('stex_tp','NXT')]:
        p=payload();p['stk_daly_prm_trde_trnsn'][0][k]=v
        s=Session(p)
        with pytest.raises(ValueError):capture(s)
        assert len(s.calls)==1
def test_missing_future_duplicate_rejected():
    for mode in ('missing','future','duplicate'):
        p=payload();rows=p['stk_daly_prm_trde_trnsn']
        if mode=='missing':rows.pop()
        elif mode=='future':rows.append(dict(rows[-1],dt='20261207'))
        else:rows.append(dict(rows[-1]))
        with pytest.raises(ValueError):capture(Session(p))
def test_explicit_token_issue_fixed_path():
    s=Session({'return_code':0,'token_type':'bearer','token':TOKEN})
    assert m.issue_token(s,'fake-key','fake-secret')==TOKEN
    assert s.calls[0][0]==m.BASE_URL+m.TOKEN_PATH
    assert s.calls[0][1]['json']['grant_type']=='client_credentials'
def test_private_output_no_overwrite(tmp_path):
    f=tmp_path/'receipt.json';r=capture(Session());m.save_new(f,r)
    assert json.loads(f.read_text())==r
    with pytest.raises(FileExistsError):m.save_new(f,r)

def test_double_negative_net_only_and_accounting():
    p=payload();r=p['stk_daly_prm_trde_trnsn'][0]
    r.update(prm_buy_qty='100',prm_sell_qty='120',prm_netprps_qty='--20')
    assert capture(Session(p))['report']['positive_native_net_days']==4
    for k,v in [('prm_netprps_qty','--21'),('prm_netprps_qty','---20'),('prm_buy_qty','--100')]:
        q=payload();q['stk_daly_prm_trde_trnsn'][0].update(r);q['stk_daly_prm_trde_trnsn'][0][k]=v
        with pytest.raises(ValueError):capture(Session(q))
