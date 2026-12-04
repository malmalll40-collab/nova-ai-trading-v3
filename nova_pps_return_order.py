"""Retrospective cohort mean ranking, not a stock-level return prediction.
Frozen 3-year PPS replay (PR #199/#200), mature signals through 2026-11-26.
Net 5-session return, next open to fifth close, 15 bps per side.
Nested cohorts are never added together; choose the deepest verified lane.
"""
VERSION='NOVA-PPS-RETURN-ORDER-V1'
# Known outcomes only; small cohorts shown explicitly.
PPS={'pro':(8.47825,15),'energy':(6.86545,25),'atr':(6.5445,51),'core_eligible_scope':(.71631,3282)}
NOT_PPS={'pro':(2.71853,75),'energy':(2.17525,153),'atr':(1.37975,436)}
BASE={'pro':(3.67849,90),'energy':(2.834,178),'atr':(1.9206,487)}
ORDER=('pro','energy','atr','core_eligible_scope')
def estimate(row,p):
    if p and p['status']=='READY':
        for lane in ORDER:
            if lane in p['pps_lanes']:
                return measure(lane,'PPS',PPS[lane])
        for lane in ORDER:
            if lane in p['lanes'] and lane in NOT_PPS:
                return measure(lane,'NOT_PPS',NOT_PPS[lane])
    # The original confirmed selection has a cohort baseline even when the PPS
    # record is missing. Do not label it as a verified PPS or non-PPS result.
    for lane in ORDER:
        if lane in row['signals'] and lane in BASE:
            return measure(lane,'BASELINE_ONLY',BASE[lane])
    return dict(status='UNAVAILABLE',mean_net_pct=None,known_n=None,lane=None,cohort=None)
def measure(lane,cohort,v):
    return dict(status='AVAILABLE',mean_net_pct=v[0],known_n=v[1],lane=lane,cohort=cohort)
def order_rows(rows,days):
    index={(d['day'],p['symbol']):p for d in days for p in d['rows'] if p.get('symbol')}
    for r in rows:r['return_research']=estimate(r,index.get((r['day'],r['symbol'])))
    rows.sort(key=lambda r:(r['return_research']['status']!='AVAILABLE',-(r['return_research']['mean_net_pct'] or 0),-(r['return_research']['known_n'] or 0),-int(r['day']),r['symbol']))
    for i,r in enumerate(rows,1):r['research_rank']=i
    return dict(version=VERSION,sort='HISTORICAL_COHORT_MEAN_NET_DESC',mature_cutoff='20261126',hold_sessions=5,cost_bps_per_side=15,retrospective=True,independent_future_verified=False,individual_prediction=False,research_only=True,orders_enabled=False)
def self_test():
    d='20261120'
    rows=[dict(day=d,symbol='000004.KS',signals=['ai']),dict(day=d,symbol='000001.KS',signals=['pps_atr']),dict(day=d,symbol='000002.KS',signals=['pps_pro','pps_atr']),dict(day=d,symbol='000003.KQ',signals=['pro']),dict(day=d,symbol='000005.KS',signals=['atr'])]
    ps=[dict(day=d,rows=[dict(symbol='000001.KS',status='READY',lanes=['atr'],pps_lanes=['atr']),dict(symbol='000002.KS',status='READY',lanes=['atr','energy','pro'],pps_lanes=['atr','energy','pro']),dict(symbol='000005.KS',status='READY',lanes=['atr'],pps_lanes=[])])]
    m=order_rows(rows,ps)
    assert [r['symbol'] for r in rows]==['000002.KS','000001.KS','000003.KQ','000005.KS','000004.KS']
    assert rows[0]['return_research']['known_n']==15 and rows[0]['return_research']['mean_net_pct']==8.47825
    assert rows[2]['return_research']['cohort']=='BASELINE_ONLY' and rows[3]['return_research']['cohort']=='NOT_PPS'
    assert rows[-1]['return_research']['status']=='UNAVAILABLE' and rows[-1]['return_research']['mean_net_pct'] is None
    assert [r['research_rank'] for r in rows]==[1,2,3,4,5]
    assert m['individual_prediction'] is False and m['orders_enabled'] is False
    assert estimate({'signals':['pps_atr']},None)['status']=='UNAVAILABLE'
    assert estimate({'signals':['atr']},{'status':'UNAVAILABLE'})['cohort']=='BASELINE_ONLY'
    print('PPS_RETURN_ORDER_SYNTHETIC_OK')
if __name__=='__main__':self_test()
