import pandas as pd
import pytest
from nova_rre_outcome_audit import describe,OutcomeAudit

def row(code,day,net,mae=-1,status='resolved'):
    return dict(code=code,day=day,net=net,mae=mae,status=status,context='up_to_3pct',overlap='not_union')

def test_outlier_and_unknown_sensitivity():
    q=describe([row('A','20260101',30),row('B','20260102',-2),row('B','20260103',-4),row('C','20260104',None,None,'unknown')])
    assert q['resolved']==3 and q['entries']==4
    assert q['median_pct']==-2 and q['top5pct_removed_mean_pct']==-3
    assert q['stock_concentration']['worst_exclusion_mean_pct']==-3
    assert q['unknown_minus100_sensitivity_pct']==-19

def test_no_resolved_outcomes_not_zero_returns():
    q=describe([row('A','20260101',None,None,'pending')])
    assert q['median_pct'] is None and q['unknown_minus100_sensitivity_pct'] is None
    assert q['stock_concentration']['groups']==0

def test_union_overlap_reconciles_without_symbol_export():
    a=OutcomeAudit();g=pd.DataFrame({'close':[100,101]})
    m=pd.DataFrame({'down_reclaim_control':[False,True],'down_failed_break':[False,True],'down_confirmed_break':[False,False]})
    a.observe('KOSPI','PRIVATE_SYMBOL','20260105','down_union','resolved',2,-1,g,1,m)
    r=dict(market='KOSPI',period='2026',rule='down_union',entries=1,resolved=1,pending=0,unknown=0,split_boundary=0)
    q=a.report([r])
    assert 'PRIVATE_SYMBOL' not in str(q)
    assert q['results'][0]['union_component_overlap']['down_reclaim_control+down_failed_break']['n']==1
    with pytest.raises(ValueError):a.report([dict(r,entries=2)])


def test_strict_json_report_serialization_with_numpy_outcomes():
    import json
    import numpy as np
    a=OutcomeAudit()
    g=pd.DataFrame({'close':[100.,101.,102.,103.]})
    m=pd.DataFrame(index=g.index)
    a.observe('KOSPI','A','20260105','down_failed_break','resolved',np.float64(3),np.float64(-6),g,1,m)
    a.observe('KOSPI','B','20260205','down_failed_break','resolved',np.float64(-1),np.float64(-1),g,2,m)
    a.observe('KOSPI','C','20260206','down_failed_break','pending',None,None,g,3,m)
    r=dict(market='KOSPI',period='2026',rule='down_failed_break',entries=3,resolved=2,pending=1,unknown=0,split_boundary=0)
    q=json.loads(json.dumps(a.report([r]),allow_nan=False))['results'][0]
    assert q['positive_month_count']==1 and type(q['positive_month_count']) is int
    assert q['month_count']==2 and q['adverse5_pct']==50
    assert q['resolved']==2 and q['statuses']['pending']==1
