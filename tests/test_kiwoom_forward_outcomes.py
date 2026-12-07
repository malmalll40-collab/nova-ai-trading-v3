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
