from datetime import date,datetime,timedelta
from types import SimpleNamespace
from krx_publication import KST
import nova_kiwoom_forward_outcomes as m
import pytest

DAYS=[date(2026,12,d) for d in (7,8,9,10,11,14,15,16,17,18,21)]
NOW=datetime(2026,12,22,9,tzinfo=KST)
def projection(day=8,hour=2):
    return dict(state='STORED_RESEARCH_ONLY',symbol=m.SYMBOL,asof='2026-12-04',
        stored_at=datetime(2026,12,day,hour,tzinfo=KST).isoformat(),
        change5_native_points='20',latest_native_strength='120',mean5_native_strength='110')

class Cal:
    def session_open(self,s):
        return SimpleNamespace(to_pydatetime=lambda:datetime.fromisoformat(s).replace(hour=9,tzinfo=KST))

def planner(p,now):
    return m.plan(p,now,calendar=Cal(),sessions=DAYS)

def load(d):
    i=DAYS.index(d);prev=100+i
    return dict(day=d.isoformat(),symbol=m.SYMBOL,Open=prev,High=prev+3,Low=prev-1,
                Close=prev+1,Volume=100,shares=1000,delta=1)

def test_next_open_is_strictly_after_storage():
    assert planner(projection(),NOW)==DAYS[:6]
    assert planner(projection(hour=9),NOW)==DAYS[1:7]
    with pytest.raises(ValueError,match='NOT_YET_STORED'):
        planner(projection(),datetime(2026,12,8,1,tzinfo=KST))

def test_no_outcome_reads_until_all_sessions_published():
    calls=[]
    q=m.audit([projection()],now=NOW,published={'20261207','20261208'},load=lambda d:calls.append(d),planner=planner)
    assert not calls and q['matured']==0 and q['rows'][0]['state']=='OUTCOME_NOT_YET_PUBLISHED'
    assert not q['performance_established']

def test_outcomes_costs_overlap_and_small_sample():
    q=m.audit([projection(8),projection(9)],now=NOW,published={d.strftime('%Y%m%d') for d in DAYS},load=load,planner=planner)
    assert q['matured']==1 and q['candidate_matured']==1
    assert q['rows'][1]['state']=='OVERLAP_EXCLUDED'
    assert float(q['rows'][0]['net_pct'])>0 and float(q['rows'][0]['net_pct'])<5
    assert not q['independent_sample_sufficient'] and not q['signal_authorized']

def test_missing_or_adjusted_price_path_rejected():
    def changed(d):
        r=load(d)
        if d.day==10:r['shares']=2000
        return r
    q=m.audit([projection()],now=NOW,published={d.strftime('%Y%m%d') for d in DAYS},load=changed,planner=planner)
    assert q['matured']==0 and q['rows'][0]['state']=='OUTCOME_UNAVAILABLE'
    assert m.audit([],now=NOW,published=set(),load=load)['state']=='NO_EVIDENCE'


def test_candidate_comparison_withholds_small_sample_rates():
    a=dict(state='OUTCOME_MATURED',candidate=True,positive=True,clean=True,net_pct='4',mae_pct='-1')
    b=dict(state='OUTCOME_MATURED',candidate=False,positive=False,clean=False,net_pct='-3',mae_pct='-6')
    q=m.compare([a,b,dict(state='OVERLAP_EXCLUDED'),dict(state='OUTCOME_NOT_YET_PUBLISHED'),dict(state='OUTCOME_UNAVAILABLE')])
    assert q['candidate']['n']==1 and q['candidate']['clean']==1
    assert q['noncandidate']['n']==1 and q['noncandidate']['adverse']==1
    assert q['all_eligible']['n']==2 and q['all_eligible']['mean_net_pct'] is None
    assert q['candidate']['clean_rate_pct'] is None and q['noncandidate']['positive_rate_pct'] is None
    assert q['counts']==dict(OUTCOME_MATURED=2,OUTCOME_NOT_YET_PUBLISHED=1,OUTCOME_UNAVAILABLE=1,OVERLAP_EXCLUDED=1)
    assert not q['comparison_sample_sufficient'] and not q['uplift_verified']
    assert q['pilot_cap_prevents_statistical_validation']

def test_descriptive_rate_never_implies_independent_validation():
    a=dict(state='OUTCOME_MATURED',candidate=True,positive=True,clean=False,net_pct='2',mae_pct='-1')
    q=m.compare([a.copy() for _ in range(10)])
    assert q['candidate']['positive_rate_pct']=='100.00'
    assert q['candidate']['mean_net_pct']=='2.0000'
    assert q['noncandidate']['n']==0 and q['noncandidate']['positive_rate_pct'] is None
    assert not q['comparison_sample_sufficient'] and not q['performance_established']
