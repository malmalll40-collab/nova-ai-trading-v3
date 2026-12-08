import pandas as pd
import nova_official_panel_breadth as m
from nova_official_contiguous_segments import summarize as segment_summary
from nova_official_volume_robustness import summarize as baseline

def data(n=110):
    days=[d.strftime('%Y%m%d') for d in pd.bdate_range(end='2026-12-04',periods=n)]
    rows={d:(1000+i,1010+i,990+i,1000+i,1000,10000,1) for i,d in enumerate(days)}
    return rows,days

def test_breadth_causal_and_resets_after_boundary():
    rows,days=data()
    history={'005930.KS':rows}
    a=m.breadth(history,days,list(history))['.KS']
    assert a[days[19]]==[0,0] and a[days[20]]==[1,1]
    changed=dict(rows);changed[days[60]]=None
    b=m.breadth({'005930.KS':changed},days,list(history))['.KS']
    assert all(a[d]==b[d] for d in days[:60])
    assert b[days[80]]==[0,0] and b[days[81]]==[1,1]

def test_breadth_buckets_fixed_and_minimum_peers():
    assert m.bucket(14,14)=='UNAVAILABLE'
    assert m.bucket(15,4)=='LOW_BREADTH'
    assert m.bucket(15,5)=='MIXED_BREADTH'
    assert m.bucket(15,10)=='MIXED_BREADTH'
    assert m.bucket(15,11)=='HIGH_BREADTH'

def test_attribution_reconciles_baseline_with_insufficient_peers():
    rows,days=data()
    history={'005930.KS':rows}
    symbols=list(history)
    b=baseline(history,days,symbols)
    s=segment_summary(history,days,symbols,baseline_report=b)
    q=m.summarize(history,days,symbols,segment_report=s)
    k=q['markets']['KOSPI']
    assert k['UNAVAILABLE']['eligible']==s['markets']['KOSPI']['cohorts']['full_history_ready']['eligible']
    assert all(k[x]['eligible']==0 for x in m.BUCKETS if x!='UNAVAILABLE')
    assert q['same_baseline_entries_reconciled'] and not q['marketwide'] and not q['signal_authorized']
