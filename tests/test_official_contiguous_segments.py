from datetime import date
import pandas as pd
import pytest
import nova_official_contiguous_segments as m
from nova_official_volume_robustness import summarize as baseline

def bars(n=650):
    days=[d.strftime('%Y%m%d') for d in pd.bdate_range(end='2026-12-04',periods=n)]
    rows={}
    for i,d in enumerate(days):
        c=1000+i
        rows[d]=(c,c+10,c-10,c,1000,10000,1)
    return rows,days

def test_segments_restart_after_gap_inactive_share_and_price_breaks():
    rows,days=bars(12)
    del rows[days[2]]
    rows[days[4]]=None
    for d in days[6:]:rows[d]=(*rows[d][:5],20000,rows[d][6])
    rows[days[8]]=(*rows[days[8]][:6],20)
    assert m.segments(rows,days)==[days[:2],days[3:4],days[5:6],days[6:8],days[8:]]
    with pytest.raises(ValueError):m.segments(rows,list(reversed(days)))

def test_recovered_segment_uses_common_evaluation_dates_and_new_warmup():
    rows,days=bars()
    for d in days[200:]:rows[d]=(*rows[d][:5],20000,rows[d][6])
    q=m.replay(rows,days)
    assert q['segments']==2 and q['longest']==450
    assert q['stats']['eligible']==len(days)-int(len(days)*.7)-m.HORIZON
    rows[days[-3]]=None
    assert m.replay(rows,days)['stats']['eligible']==q['stats']['eligible']-3

def test_segment_report_reconciles_full_baseline_and_separates_recovery():
    rows,days=bars()
    broken=dict(rows)
    broken[days[100]]=None
    history={'005930.KS':rows,'000660.KS':broken}
    symbols=sorted(history)
    b=baseline(history,days,symbols)
    q=m.summarize(history,days,symbols,baseline_report=b)
    k=q['markets']['KOSPI']
    assert k['coverage']['full_history_ready']==1
    assert k['coverage']['recovered_segments_eligible']==1
    assert k['cohorts']['full_history_ready']['eligible']==k['cohorts']['recovered_segments']['eligible']
    assert q['full_history_baseline_reconciled'] and not q['signal_authorized']
    assert not q['bridged_boundaries'] and not q['independent_holdout']
