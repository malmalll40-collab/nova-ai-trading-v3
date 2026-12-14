from datetime import date,datetime,timedelta
import pytest
from krx_publication import KST
import nova_breadth_forward_runner as runner
import nova_breadth_forward_outcomes as m

def test_runner_disabled_and_late_never_connect(monkeypatch):
    now=datetime(2026,12,9,10,tzinfo=KST)
    monkeypatch.setattr(runner.snap,'schedule',lambda n:(_ for _ in ()).throw(ValueError('ENTRY_ALREADY_OPEN')))
    assert runner.run(None,None,now=now)['state']=='DISABLED'
    assert runner.run(None,None,now=now,enabled=True)['state']=='ENTRY_ALREADY_OPEN'

def test_runner_missing_credentials_blocks(monkeypatch):
    now=datetime(2026,12,9,8,35,tzinfo=KST)
    monkeypatch.setattr(runner.snap,'schedule',lambda n:('20261208',n.replace(hour=9)))
    with pytest.raises(ValueError,match='NOT_CONFIGURED'):runner.run('source',None,now=now,enabled=True)

def test_outcome_cost_and_invalid_bar():
    days=['20261208','20261209','20261210','20261211','20261214','20261215']
    rows={d:(100,106,99,105,1000,10000,0 if i else 5) for i,d in enumerate(days)}
    net,mae=m.result_for(rows,days)
    assert net==pytest.approx(100*(105*.9985/(100*1.0015)-1))
    assert mae==pytest.approx(-1)
    rows[days[-1]]=(100,106,99,105,1000,20000,0)
    with pytest.raises(ValueError,match='OUTCOME_GAP_OR_BREAK'):m.result_for(rows,days)

def test_audit_separate_paths_and_missing_observations(monkeypatch):
    sessions=[date(2026,12,1)+timedelta(days=i) for i in range(150)]
    sessions=[d for d in sessions if d.weekday()<5]
    window=[d for d in sessions if d>=m.snap.FIRST][:60]
    panel=('005930.KS','247540.KQ')
    monkeypatch.setattr(m.snap,'PANEL',panel)
    bar=(100,106,99,105,1000,10000,0)
    def obs(d,weak=False):
        i=sessions.index(d)
        return d,dict(decision=dict(asof=sessions[i-1].strftime('%Y%m%d'),entry_day=d.isoformat(),
            rows=[dict(symbol=s,state='EVALUATED',baseline=True,exclude_weak=not weak,mixed_only=not weak) for s in panel]),
            inputs={s:[bar] for s in panel})
    items=[obs(window[0],True),obs(window[1]),obs(window[6])]
    q=m.audit(items,sessions=sessions,now=datetime(2027,4,1,10,tzinfo=KST),load=lambda s,d:bar)
    a=q['markets']['KOSPI']
    assert a['baseline']['entries']==2 and a['baseline']['overlap']==1
    assert a['exclude_weak']['entries']==1 and a['exclude_weak']['overlap']==1
    assert a['baseline']['matured']==2 and a['baseline']['clean']==2
    assert a['baseline']['mean_net_pct'] is None
    assert a['baseline']['clean_precision_pct'] is None and a['baseline']['adverse_pct'] is None
    assert q['policy_tradeoffs']['KOSPI']['exclude_weak']['withheld_decisions']==1
    assert q['policy_tradeoffs']['KOSPI']['exclude_weak']['withheld_clean_opportunities']==1
    assert q['policy_tradeoffs']['KOSPI']['exclude_weak']['retained_clean_pct']==66.67
    assert q['outcome_coverage']['KOSPI']=={'matured':3}
    assert q['coverage']['missing_observation']==57
    for market in ('KOSPI','KOSDAQ'):
        assert q['panel_coverage'][market]==dict(panel_symbols=1,evaluated=3,unavailable=0,
            expected_decisions=60,missing_session_decisions=57,evaluated_pct=5.0)
    assert not q['prospective_qualified'] and not q['signal_authorized']

def test_empty_audit_and_unpublished_outcomes(monkeypatch):
    sessions=[date(2026,12,1)+timedelta(days=i) for i in range(150)]
    sessions=[d for d in sessions if d.weekday()<5]
    now=datetime(2026,12,9,10,tzinfo=KST)
    assert m.audit([],sessions=sessions,now=now,load=lambda *a:None)['state']=='NO_EVIDENCE'
    monkeypatch.setattr(m.snap,'PANEL',('005930.KS',))
    obj=dict(decision=dict(asof='20261208',entry_day='2026-12-09',rows=[dict(symbol='005930.KS',state='EVALUATED',baseline=True,exclude_weak=True,mixed_only=True)]),inputs={})
    q=m.audit([(now.date(),obj)],sessions=sessions,now=now,load=lambda *a:pytest.fail('unpublished load'))
    assert q['markets']['KOSPI']['baseline']['pending']==1
    assert q['markets']['KOSPI']['baseline']['matured']==0


def test_observation_progress_distinguishes_preopen_and_missed(monkeypatch):
    window=[date(2026,12,9),date(2026,12,10),date(2026,12,11)]
    monkeypatch.setattr(m,'session_open',lambda d:datetime(d.year,d.month,d.day,9,tzinfo=KST))
    before=datetime(2026,12,9,8,35,tzinfo=KST)
    p=m.observation_progress(window,{},before)
    assert p['due_sessions']==0 and p['observation_coverage_pct'] is None
    assert p['awaiting_open_dates']==['2026-12-09'] and p['future_sessions']==2
    p=m.observation_progress(window,{},before.replace(hour=9,minute=0))
    assert p['missing_dates']==['2026-12-09'] and p['observation_coverage_pct']==0
    p=m.observation_progress(window,{window[0]:{}},datetime(2026,12,10,10,tzinfo=KST))
    assert p['stored_dates']==['2026-12-09'] and p['missing_dates']==['2026-12-10']
    assert p['observation_coverage_pct']==50 and p['next_unopened_date']=='2026-12-11'
    with pytest.raises(ValueError,match='FUTURE_OBSERVATION'):
        m.observation_progress(window,{window[-1]:{}},before)


def test_stored_clock_accepts_observed_preopen_but_rejects_future_or_late():
    prepared=datetime(2026,12,9,8,35,tzinfo=KST)
    stored=prepared+timedelta(seconds=30)
    opened=prepared.replace(hour=9,minute=0)
    m.validate_stored_clock(prepared,opened,stored,stored)
    m.validate_stored_clock(prepared,opened,stored,opened)
    for invalid in ((prepared,opened,stored,prepared),
                    (prepared,opened,opened,opened),
                    (prepared,opened,prepared+timedelta(seconds=121),opened),
                    (prepared,opened,prepared-timedelta(seconds=1),opened)):
        with pytest.raises(ValueError,match='STORED_CLOCK'):
            m.validate_stored_clock(*invalid)


def test_panel_coverage_distinguishes_unavailable_from_missing_session(monkeypatch):
    sessions=[date(2026,12,1)+timedelta(days=i) for i in range(150)]
    sessions=[d for d in sessions if d.weekday()<5]
    monkeypatch.setattr(m.snap,'PANEL',('005930.KS','247540.KQ'))
    day=m.snap.FIRST
    obj=dict(decision=dict(asof='20261208',entry_day=day.isoformat(),rows=[
        dict(symbol='005930.KS',state='EVALUATED',baseline=False,exclude_weak=False,mixed_only=False),
        dict(symbol='247540.KQ',state='UNAVAILABLE',baseline=False,exclude_weak=False,mixed_only=False)]),inputs={})
    before=datetime(2026,12,9,8,40,tzinfo=KST)
    q=m.audit([],sessions=sessions,now=before,load=lambda *a:pytest.fail('unexpected load'))
    assert q['panel_coverage']['KOSDAQ']['evaluated_pct'] is None
    q=m.audit([(day,obj)],sessions=sessions,now=before,load=lambda *a:pytest.fail('unexpected load'))
    assert q['panel_coverage']['KOSDAQ']==dict(panel_symbols=1,evaluated=0,unavailable=1,
        expected_decisions=1,missing_session_decisions=0,evaluated_pct=0.0)
    assert q['panel_coverage']['KOSPI']['evaluated_pct']==100.0
    q=m.audit([(day,obj)],sessions=sessions,now=datetime(2026,12,10,10,tzinfo=KST),
        load=lambda *a:pytest.fail('unexpected load'))
    assert q['panel_coverage']['KOSPI']['evaluated_pct']==50.0
    assert q['panel_coverage']['KOSDAQ']['missing_session_decisions']==1
    assert not q['signal_authorized'] and not q['orders_enabled']


def test_outcome_failure_classification_is_bounded_and_no_secret():
    assert m.outcome_failure(ValueError('PRIOR_BAR_CHANGED'))=='PRIOR_BAR_CHANGED'
    assert m.outcome_failure(ValueError('unrecognized sensitive details'))=='OTHER_VALIDATION_FAILURE'
    assert m.outcome_failure(KeyError('field'))=='MISSING_FIELD_OR_BAR'
    assert m.outcome_failure(TypeError('bad type'))=='INVALID_FIELD_TYPE'


def test_outcome_coverage_invalid_seed_and_policy_tradeoff(monkeypatch):
    sessions=[date(2026,12,1)+timedelta(days=i) for i in range(150)]
    sessions=[d for d in sessions if d.weekday()<5]
    monkeypatch.setattr(m.snap,'PANEL',('005930.KS',))
    day=m.snap.FIRST
    bar=(100,106,99,105,1000,10000,0)
    obj=dict(decision=dict(asof='20261208',entry_day=day.isoformat(),rows=[
        dict(symbol='005930.KS',state='EVALUATED',baseline=True,exclude_weak=False,mixed_only=False)]),
        inputs={'005930.KS':[(100,106,99,104,1000,10000,0)]})
    q=m.audit([(day,obj)],sessions=sessions,now=datetime(2027,4,1,10,tzinfo=KST),load=lambda s,d:bar)
    assert q['outcome_coverage']['KOSPI']=={'unavailable':1,'reason_PRIOR_BAR_CHANGED':1}
    assert q['markets']['KOSPI']['baseline']['unavailable']==1
    t=q['policy_tradeoffs']['KOSPI']['exclude_weak']
    assert t['withheld_decisions']==1 and t['withheld_clean_opportunities']==0
    assert t['retained_clean_pct'] is None
    assert not q['performance_established'] and not q['signal_authorized']


def test_backup_seen_day_never_recalculates_or_inserts(monkeypatch):
    import sys
    from types import SimpleNamespace
    from contextlib import nullcontext
    now=datetime(2026,12,15,8,47,tzinfo=KST)
    monkeypatch.setattr(runner.snap,'schedule',lambda n:('20261214',n.replace(hour=9,minute=0)))
    monkeypatch.setattr(runner.store,'options',lambda d:None)
    monkeypatch.setattr(runner.store,'scope',lambda c:None)
    monkeypatch.setattr(runner.store,'collect',lambda *a,**kw:pytest.fail("recalculated"))
    def execute(sql,params=None):
        if sql=="SET TRANSACTION READ ONLY":return
        assert sql.startswith("SELECT digest FROM ") and params==(now.date(),)
        return SimpleNamespace(fetchone=lambda:("a"*64,))
    monkeypatch.setitem(sys.modules,"psycopg",SimpleNamespace(connect=lambda *a,**kw:nullcontext(SimpleNamespace(execute=execute))))
    q=runner.run("unused","unused",now=now,enabled=True)
    assert q["state"]=="ALREADY_STORED_NO_RETRY" and q["db_write"] is False and q["orders_enabled"] is False
