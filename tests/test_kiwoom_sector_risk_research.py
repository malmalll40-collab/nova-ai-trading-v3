from datetime import date
import pytest
import nova_kiwoom_sector_risk_research as m

DAYS=[date(2026,11,30),date(2026,12,1),date(2026,12,2),date(2026,12,3),date(2026,12,4)]
TODAY=date(2026,12,8)

def short_payload():
    return {'return_code':0,'shrts_trnsn':[dict(dt=d.strftime('%Y%m%d'),trde_qty='1000',shrts_qty=str(i*10),trde_wght=str(i)) for i,d in enumerate(DAYS)]}

def lending_payload():
    return {'return_code':0,'dbrt_trde_trnsn':[dict(dt=d.strftime('%Y%m%d'),dbrt_trde_cntrcnt='20',dbrt_trde_rpy='10',rmnd=str(100+i*10)) for i,d in enumerate(DAYS)]}

def test_short_ratio_is_transaction_not_balance():
    q=m.short_sale(short_payload(),DAYS,TODAY)
    assert q['weighted_ratio5_pct']=='2.0000' and q['change5_points']=='4.0000'
    assert q['series'][0]['short_volume_native']==0
    assert not q['short_balance_available'] and not q['signal_authorized'] and not q['scope_verified']

def test_short_fails_on_bad_scope_or_values():
    for change in ('missing','duplicate','later','overflow','ratio','zero_volume'):
        p=short_payload();r=p['shrts_trnsn']
        if change=='missing':r.pop()
        if change=='duplicate':r.append(dict(r[0]))
        if change=='later':r[0]['dt']='20261207'
        if change=='overflow':r[0]['shrts_qty']='1001'
        if change=='ratio':r[0]['trde_wght']='101'
        if change=='zero_volume':r[0]['trde_qty']='0'
        with pytest.raises(ValueError):m.short_sale(p,DAYS,TODAY)

def test_lending_balance_chain_diagnostic_only():
    p=lending_payload()
    q=m.stock_lending(p,DAYS,TODAY)
    assert q['net_borrow5_native']==50 and q['balance_change5_native']==40
    assert q['balance_chain_matching_transitions']==4
    assert not q['balance_is_short_interest'] and not q['short_covering_inferred']
    p['dbrt_trde_trnsn'][-1]['rmnd']='999'
    assert m.stock_lending(p,DAYS,TODAY)['balance_chain_matching_transitions']==3
    p['dbrt_trde_trnsn'][0].pop('rmnd')
    with pytest.raises(ValueError):m.stock_lending(p,DAYS,TODAY)

def test_sector_snapshot_does_not_claim_historical_date_or_membership():
    p={'return_code':0,'inds_netprps':[dict(inds_cd='001',inds_nm='시장',frgnr_netprps='+10',orgn_netprps='20',flu_rt='1.25'),dict(inds_cd='002',inds_nm='업종',frgnr_netprps='0',orgn_netprps='-1',flu_rt='-0.1')]}
    kw=dict(requested_day=DAYS[-1],today=TODAY,market='KOSPI')
    q=m.sector_snapshot(p,**kw)
    assert q['joint_positive_count']==1
    assert not q['response_day_verified'] and not q['industry_membership_verified'] and not q['industry_rotation_signal']
    p['inds_netprps'].append(dict(p['inds_netprps'][0]))
    with pytest.raises(ValueError):m.sector_snapshot(p,**kw)

def test_relative_strength_uses_aligned_prices_not_verified_membership():
    d=[date(2026,11,27),*DAYS]
    a=[(day.isoformat(),str(100+i*2)) for i,day in enumerate(d)]
    b=[(day.isoformat(),str(100+i)) for i,day in enumerate(d)]
    c=[(day.isoformat(),'100') for day in d]
    q=m.relative_strength(a,b,c)
    assert q['stock_minus_sector_points']=='5.0000' and q['sector_minus_market_points']=='5.0000'
    assert not q['industry_membership_verified'] and not q['adjustment_verified']
    b[-1]=('2026-12-07','105')
    with pytest.raises(ValueError,match='ALIGNMENT'):m.relative_strength(a,b,c)
