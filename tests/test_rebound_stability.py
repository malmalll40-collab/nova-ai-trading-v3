import pytest
import pandas as pd
from nova_rebound_stability import StabilityAudit

def fixture():
    days=pd.bdate_range('2024-01-01',periods=600).strftime('%Y%m%d').tolist()
    a=StabilityAudit(days)
    reports={m:dict(results={}) for m in ('KOSPI','KOSDAQ')}
    return a,days,reports

def test_empty_audit_never_passes():
    a,days,r=fixture()
    q=a.report(r)
    assert not q['signal_authorized']
    assert 'TOTAL_SAMPLE_SHORT' in q['markets']['KOSPI']['rebound']['reasons']

def test_duplicate_and_invalid_cost_are_rejected():
    a,days,r=fixture();f=a.observer('KOSPI')
    f('rebound',days[0],'000001',2.,1.,-1.)
    with pytest.raises(ValueError,match='DUPLICATE_ENTRY'):f('rebound',days[0],'000001',2.,1.,-1.)
    with pytest.raises(ValueError,match='ENTRY'):f('rebound',days[1],'000001',1.,2.,-1.)

def test_aggregate_reconciliation_and_small_sample():
    a,days,r=fixture();f=a.observer('KOSDAQ')
    f('rebound',days[0],'000001',2.,1.,-1.)
    row=dict(entries=1,net_sum=2.,stress_sum=1.,adverse=0,eligible=1)
    r['KOSDAQ']['results']={'rebound_all':row,'rebound_2024':row}
    q=a.report(r)['markets']['KOSDAQ']['rebound']
    assert q['active_blocks']==1 and q['worst_leave_one_block_stress_pct'] is None
    assert not q['proposed_research_floor_met']
    row['net_sum']=3.
    with pytest.raises(ValueError,match='ENTRY_RECONCILIATION'):a.report(r)

def test_positive_average_does_not_hide_bad_year():
    a,days,r=fixture();f=a.observer('KOSDAQ')
    for day,net in [(days[0],-2.),(next(x for x in days if x.startswith('2025')),6.)]:
        f('rebound',day,'000001',net,net-.3,-1.)
    r['KOSDAQ']['results']={'rebound_all':dict(entries=2,net_sum=4.,stress_sum=3.4,adverse=0,eligible=2),
        'rebound_2024':dict(entries=1,net_sum=-2.,eligible=1),'rebound_2025':dict(entries=1,net_sum=6.,eligible=1)}
    q=a.report(r)['markets']['KOSDAQ']['rebound']
    assert q['aggregate']['mean_stress_pct']>0 and 'YEAR_STRESS_NONPOSITIVE_OR_UNKNOWN' in q['reasons']
    assert q['leave_one_year_stress_pct']['2025']<0
