from datetime import datetime,timedelta
import pytest
import pandas as pd
from krx_publication import KST
import nova_atr_forward_outcomes as o
import nova_atr_forward_runner as r

def test_disabled_and_default_read_only(monkeypatch):
    def forbidden(*args):raise AssertionError('unexpected call')
    monkeypatch.setattr(r.source,'prepare',forbidden)
    assert r.run('observe',apply=True,env={})['state']=='DISABLED'
    with pytest.raises(ValueError,match='CONFIGURATION'):r.run('observe',apply=True,env={'NOVA_ATR_FORWARD_ENABLED':'1'})
    monkeypatch.setattr(r.source,'prepare',lambda *args:dict(asof='2026-12-11',reports={'KOSPI':dict(rows=[],eligible_history_count=3)}))
    monkeypatch.setattr(r.store,'persist',forbidden)
    assert r.run('observe','fixture',env={'NOVA_ATR_FORWARD_ENABLED':'1','NOVA_ATR_SOURCE_READ_DSN':'fixture'})['state']=='ATR_PREFLIGHT_ONLY'

def test_source_revision_and_late_receipt():
    now=datetime(2026,12,14,8,30,tzinfo=KST)
    q=dict(asof='2026-12-11',source_days=[['20261211','a']],reports={})
    assert o.replay_batch(q,{},['20261211'],[['20261211','a']],{'20261211':now},now)==[]
    with pytest.raises(ValueError,match='SOURCE_REVISION_OR_LATE'):o.replay_batch(q,{},['20261211'],[['20261211','b']],{'20261211':now},now)
    with pytest.raises(ValueError,match='SOURCE_REVISION_OR_LATE'):o.replay_batch(q,{},['20261211'],[['20261211','a']],{'20261211':now+timedelta(seconds=1)},now)

def test_pending_not_zero_and_duplicate_guard():
    x=dict(id='a',rule='R1_RET20',state='AWAITING_PUBLISHED_ENTRY')
    q=o.summarize([x])['R1_RET20']
    assert q['observed']==1 and q['resolved']==0 and q['mean_net_pct'] is None
    with pytest.raises(ValueError,match='DUPLICATE_CANDIDATE'):o.summarize([x,x])

def test_resolved_only_mean():
    rows=[dict(id='a',rule='R1_RET20',state='TARGET',net_pct=3.,stress_pct=2.7),dict(id='b',rule='R1_RET20',state='STOP',net_pct=-1.,stress_pct=-1.3),dict(id='c',rule='R1_RET20',state='UNRESOLVED_MATURE')]
    q=o.summarize(rows)['R1_RET20']
    assert q['resolved']==2 and q['observed']==3 and q['mean_net_pct']==1. and q['win_pct']==50.
