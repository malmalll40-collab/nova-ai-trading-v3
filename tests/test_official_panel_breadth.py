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


def test_filter_reentry_uses_independent_nonoverlap_paths():
    stats={k:m.empty() for k in m.POLICIES}
    last={k:-1 for k in m.POLICIES}
    m.policy_step(stats,last,0,'LOW_BREADTH',True,-4.,-6.)
    m.policy_step(stats,last,1,'MIXED_BREADTH',True,4.,-1.)
    m.policy_step(stats,last,6,'HIGH_BREADTH',True,-2.,-3.)
    m.policy_step(stats,last,7,'MIXED_BREADTH',True,5.,-1.)
    assert stats['baseline']['entries']==2 and stats['baseline']['wins']==0
    assert stats['mixed_only']['entries']==2 and stats['mixed_only']['wins']==2
    assert stats['exclude_weak']['entries']==2 and stats['exclude_weak']['wins']==2
    assert all(q['eligible']==4 and q['clean_opportunities']==2 for q in stats.values())
    assert stats['mixed_only']['clean_captured']==2

def test_unavailable_context_excluded_from_both_research_filters():
    stats={k:m.empty() for k in m.POLICIES}
    m.policy_step(stats,{k:-1 for k in m.POLICIES},0,'UNAVAILABLE',True,4.,-1.)
    assert stats['baseline']['entries']==1
    assert stats['exclude_weak']['entries']==stats['mixed_only']['entries']==0
    assert all(q['clean_opportunities']==1 for q in stats.values())


def test_temporal_blocks_partition_mature_global_dates():
    _,days=data(650)
    lookup,bounds=m.periods(days)
    assert m.historical_cutoff(days)==int(len(days)*.7)==454
    assert list(lookup)==days[454:-5]
    assert len(bounds)==3
    assert [sum(x==i for x in lookup.values()) for i in range(3)]==[63,64,64]
    assert bounds[0]['first_day']==days[454] and bounds[-1]['last_day']==days[-6]

def test_period_attribution_preserves_open_position_across_boundary():
    stats={k:m.empty() for k in m.POLICIES}
    blocks=[{k:m.empty() for k in m.POLICIES} for _ in range(2)]
    last={k:-1 for k in m.POLICIES}
    m.policy_step(stats,last,0,'MIXED_BREADTH',True,4.,-1.,period=blocks[0])
    m.policy_step(stats,last,1,'MIXED_BREADTH',True,4.,-1.,period=blocks[1])
    m.policy_step(stats,last,6,'MIXED_BREADTH',True,-1.,-2.,period=blocks[1])
    for k in m.POLICIES:
        assert blocks[0][k]['entries']==1 and blocks[1][k]['entries']==1
        assert blocks[1][k]['buys']==2
        assert all(abs(stats[k][x]-sum(b[k][x] for b in blocks))<1e-9 for x in m.empty())
