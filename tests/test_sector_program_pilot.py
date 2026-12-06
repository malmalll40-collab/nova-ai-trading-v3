from datetime import date,datetime,timedelta
import pytest
import nova_sector_program_pilot as p
from krx_publication import KST

DAYS=[date(2026,11,2)+timedelta(days=i) for i in range(35) if (date(2026,11,2)+timedelta(days=i)).weekday()<5]
ASOF=DAYS[-1]
NOW=datetime(2026,12,7,9,tzinfo=KST)
DAYS=DAYS+[NOW.date()]
WINDOW=DAYS[-22:-1]

def index_payload(code,shift=0):
    return {'output1':{'bstp_cls_code':code,'hts_kor_isnm':'테스트 지수'},'output2':[
        {'stck_bsop_date':d.strftime('%Y%m%d'),'bstp_nmix_oprc':str(100+i+shift),'bstp_nmix_hgpr':str(102+i+shift),
         'bstp_nmix_lwpr':str(99+i+shift),'bstp_nmix_prpr':str(101+i+shift)} for i,d in enumerate(WINDOW)]}

def program_payload():
    return {'output':[{'stck_bsop_date':d.strftime('%Y%m%d'),'whol_smtn_shnu_vol':'120',
        'whol_smtn_seln_vol':'100','whol_smtn_ntby_qty':'20'} for d in WINDOW[-5:]]}

class Fake:
    def __init__(self):self.calls=[]
    def get(self,path,tr,params):
        self.calls.append((path,tr,params))
        if path==p.INDEX_PATH:return index_payload(params['FID_INPUT_ISCD'])
        return program_payload()

def test_pilot_three_calls_and_no_live_authorization(monkeypatch):
    monkeypatch.setattr(p,'get_krx_session_dates',lambda *a:DAYS)
    api=Fake()
    r=p.collect(api,symbol='000660.KS',market='KOSPI',sector_code='1234',asof=ASOF,now=NOW)
    assert len(api.calls)==3 and r['provider_get_calls']==3
    assert api.calls[0][1]=='FHKUP03500100' and api.calls[-1][1]=='FHPPG04650201'
    assert api.calls[-1][2]['FID_COND_MRKT_DIV_CODE']=='J'
    assert r['sector']['excess_return_20d_pp']==0 and r['program']['net_shares_5d']==100
    assert r['research_only'] and not r['orders_enabled'] and not r['membership_verified'] and not r['storage_written']

def test_publication_pending_no_provider_call(monkeypatch):
    monkeypatch.setattr(p,'get_krx_session_dates',lambda *a:DAYS)
    api=Fake()
    with pytest.raises(ValueError,match='PUBLICATION_PENDING'):
        p.collect(api,symbol='000660.KS',market='KOSPI',sector_code='1234',asof=ASOF,now=NOW.replace(hour=7))
    assert not api.calls

def test_index_identity_and_contiguous_history():
    data=index_payload('1234')
    with pytest.raises(ValueError,match='INDEX_IDENTITY'):p.index_series(data,'4321',WINDOW)
    data['output2'].pop(3)
    with pytest.raises(ValueError,match='MISSING_SESSION'):p.index_series(data,'1234',WINDOW)

def test_reject_future_and_duplicate():
    data=program_payload();data['output'].append(dict(data['output'][-1],stck_bsop_date=NOW.strftime('%Y%m%d')))
    with pytest.raises(ValueError,match='FUTURE_ROW'):p.program_features(data,WINDOW[-5:])
    data=program_payload();data['output'].append(data['output'][-1])
    with pytest.raises(ValueError,match='SESSION_OR_DUPLICATE'):p.program_features(data,WINDOW[-5:])

def test_program_accounting_and_zero_unknown():
    data=program_payload();data['output'][0]['whol_smtn_ntby_qty']='999'
    with pytest.raises(ValueError,match='PROGRAM_SHARE_ACCOUNTING'):p.program_features(data,WINDOW[-5:])
    data=program_payload()
    for row in data['output']:
        for key in ('whol_smtn_shnu_vol','whol_smtn_seln_vol','whol_smtn_ntby_qty'):row[key]='0'
    assert p.program_features(data,WINDOW[-5:])['net_to_gross_program_shares_5d_pct'] is None

def test_relative_strength_excess_not_prediction():
    a=list(range(100,121));b=[100]*21
    assert p.relative_strength(a,b)['excess_return_20d_pp']==20
    with pytest.raises(ValueError):p.relative_strength(a[:-1],b)

def test_invalid_ohlc_and_nonfinite():
    data=index_payload('1234');data['output2'][0]['bstp_nmix_lwpr']='999'
    with pytest.raises(ValueError,match='INDEX_OHLC'):p.index_series(data,'1234',WINDOW)
    with pytest.raises(ValueError,match='NUMBER'):p.number('NaN')

def test_market_and_sector_guard_no_provider_call():
    api=Fake()
    for market,code in [('KOSDAQ','1234'),('KOSPI','0001')]:
        with pytest.raises(ValueError):p.collect(api,symbol='000660.KS',market=market,sector_code=code,asof=ASOF,now=NOW)
    assert not api.calls
