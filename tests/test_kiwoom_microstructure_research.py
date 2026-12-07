from datetime import date,datetime
import pytest
from krx_publication import KST
import nova_kiwoom_microstructure_research as m

DAY=date(2026,12,8)
NOW=datetime(2026,12,8,10,0,3,tzinfo=KST)
SYMBOL='005930.KS'

def test_profile_selected_rows_not_complete_histogram():
    p={'return_code':0,'prps_cnctr':[dict(stk_cd='005930',pric_strt='100',pric_end='110',cur_prc='-105',prps_qty='1000',prps_rt='30.0'),
        dict(stk_cd='005930',pric_strt='120',pric_end='130',cur_prc='-105',prps_qty='2000',prps_rt='50.0')]}
    kw=dict(symbol=SYMBOL,observed_at=NOW,cycle_days=50,requested_market='KOSPI')
    q=m.profile_snapshot(p,**kw)
    assert [r['position'] for r in q['rows']]==['INSIDE','ABOVE']
    assert not q['complete_histogram'] and not q['signal_authorized']
    assert m.profile_snapshot(p,**dict(kw,symbol='000660.KS'))['state']=='SYMBOL_NOT_IN_RETURNED_SELECTION'
    p['prps_cnctr'].append(dict(p['prps_cnctr'][0]))
    with pytest.raises(ValueError):m.profile_snapshot(p,**kw)

def depth():
    p={'return_code':0,'bid_req_base_tm':'100000'}
    for side in ('buy','sel'):
        for n in range(1,11):
            prefix=side+'_fpr_' if n==1 else side+'_'+str(n)+'th_pre_'
            p[prefix+'bid']=str(101-n if side=='buy' else 100+n)
            p[prefix+'req']='20' if side=='buy' else '10'
    return p

def test_depth_validates_geometry_and_not_executed_flow():
    kw=dict(symbol=SYMBOL,observed_at=NOW,session_day=DAY)
    q=m.depth_snapshot(depth(),**kw)
    assert q['spread_native']==1 and q['depth_imbalance']=='0.3333'
    assert q['bid_total10_native']==200 and q['ask_total10_native']==100
    assert not q['execution_inferred'] and not q['exchange_verified']
    for patch in ({'bid_req_base_tm':'095900'},{'bid_req_base_tm':'100005'},{'buy_fpr_bid':'101'},{'buy_2th_pre_bid':'100'},{'sel_fpr_req':'-1'}):
        with pytest.raises(ValueError):m.depth_snapshot(dict(depth(),**patch),**kw)

def event(cum='100',t='100000'):
    return {'type':'0B','item':'005930','values':{'9081':'KRX','290':'2','20':t,'10':'-105','13':cum,'1316':'10','1315':'5','1314':'5','228':'120.00'}}

def test_trade_only_explicit_fields_same_venue_and_recent_time():
    kw=dict(symbol=SYMBOL,observed_at=NOW,session_day=DAY)
    q=m.trade_event(event(),**kw)
    assert q['price_native']==105 and q['net_native']==5
    assert not q['stream_connected'] and not q['sequence_verified']
    for field,value in [('9081','NXT'),('290','3'),('1314','6'),('1316',''),('20','095900'),('20','100005')]:
        p=event();p['values'][field]=value
        with pytest.raises(ValueError):m.trade_event(p,**kw)

def test_event_window_rejects_reset_and_does_not_fill_gaps():
    kw=dict(symbol=SYMBOL,observed_at=NOW,session_day=DAY)
    a=m.trade_event(event(),**kw);b=m.trade_event(event('115','100001'),**kw)
    c=m.trade_event(event('140','100002'),**kw)
    q=m.summarize_events([a,b,c])
    assert q['gap_transitions']==1 and q['observed_net_native']==15
    assert not q['complete_stream_verified'] and not q['execution_signal']
    with pytest.raises(ValueError):m.summarize_events([a,a])
    with pytest.raises(ValueError):m.summarize_events([b,a])
