from datetime import date
import pytest
import nova_kiwoom_regular_crosscheck as m

DAY=date(2026,12,4)
def payload():
    return dict(return_code=0,stk_cd='005930',result_list=[dict(dt='20261204',open_pric='100',high_pric='110',low_pric='90',cur_prc='105',trde_qty='1000')])
def records():
    return {s:dict(source=s,symbol='005930',session_date=DAY.isoformat(),scope=m.SCOPE,scope_verified=True,completed=True,open=100,high=110,low=90,close=105,volume=1000) for s in m.SOURCES}
def compare(r,latest=DAY):
    return m.compare(r,symbol='005930',session_date=DAY,latest_published=latest)

def test_kiwoom_raw_regular_parser():
    assert m.parse_kiwoom(payload(),symbol='005930',session_date=DAY)==dict(open=100,high=110,low=90,close=105,volume=1000)

def test_kiwoom_rejects_bad_response():
    for field,value in [('dt','20261205'),('cur_prc','-105'),('trde_qty','0'),('high_pric','99')]:
        p=payload();p['result_list'][0][field]=value
        with pytest.raises(ValueError):m.parse_kiwoom(p,symbol='005930',session_date=DAY)
    p=payload();p['result_list']*=2
    with pytest.raises(ValueError):m.parse_kiwoom(p,symbol='005930',session_date=DAY)

def test_exact_match_and_differences():
    r=records();q=compare(r)
    assert q['matched'] and q['state']=='EXACT_MATCH' and not q['live_promotion_authorized']
    r['KIS']['close']=104;r['KIWOOM']['volume']=999
    q=compare(r)
    assert not q['matched'] and q['mismatch_fields']=={'KIS':['close'],'KIWOOM':['volume']}

def test_scope_and_date_fail_closed():
    r=records();r['KIWOOM']['scope_verified']=False
    assert compare(r)['state']=='UNVERIFIED_SCOPE'
    r=records();r['KIS']['scope']='NXT_COMBINED'
    assert compare(r)['state']=='UNVERIFIED_SCOPE'
    r=records();del r['KIS']
    assert compare(r)['state']=='MISSING_SOURCE'
    assert compare(records(),date(2026,12,3))['state']=='INVALID_REQUEST'
    r=records();r['KRX']['volume']=True
    assert compare(r)['state']=='INVALID_BAR'


def test_numeric_broker_agreement_does_not_certify_session_or_cause():
    r=records()
    r['KRX']['volume']=26210588
    r['KIS']['volume']=r['KIWOOM']['volume']=25308141
    q=m.diagnose_values(r['KRX'],r['KIS'],r['KIWOOM'])
    assert q['value_comparison_state']=='TWO_BROKERS_MATCH_KRX_VOLUME_DIFF'
    assert q['mismatch_fields']=={'KRX':['volume'],'KIS':[]}
    assert q['krx_minus_kiwoom_volume']==902447
    assert not q['session_scope_verified'] and not q['volume_difference_cause_verified']
    assert not q['live_promotion_authorized'] and not q['orders_enabled']
    r['KRX']['volume']=r['KIS']['volume']
    q=m.diagnose_values(r['KRX'],r['KIS'],r['KIWOOM'])
    assert q['value_comparison_state']=='ALL_VALUES_MATCH' and not q['session_scope_verified']
    r['KIS']['close']=104
    assert m.diagnose_values(r['KRX'],r['KIS'],r['KIWOOM'])['value_comparison_state']=='VALUES_DIFFER'
