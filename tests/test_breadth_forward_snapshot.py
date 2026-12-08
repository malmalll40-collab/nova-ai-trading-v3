from datetime import date,datetime
from types import SimpleNamespace
import pandas as pd
import pytest
import nova_breadth_forward_snapshot as m

def fixture(monkeypatch):
    sessions=[d.date() for d in pd.bdate_range(start='2024-04-03',periods=70)]
    days=[d.strftime('%Y%m%d') for d in sessions]
    opened=datetime(2026,12,9,9,tzinfo=m.KST)
    now=opened.replace(hour=8,minute=15)
    monkeypatch.setattr(m,'schedule',lambda now:(days[-1],opened))
    monkeypatch.setattr(m,'get_krx_session_dates',lambda a,b:sessions)
    row=(1000,1010,990,1000,1000,10000,0)
    history={s:dict.fromkeys(days,row) for s in m.PANEL}
    return history,days,now

def test_fixed_panel_snapshot_and_deterministic_input_digest(monkeypatch):
    h,days,now=fixture(monkeypatch)
    a=m.prepare(h,days,now=now)
    b=m.prepare(dict(reversed(list(h.items()))),days,now=now)
    assert len(m.PANEL)==60 and len(set(m.PANEL))==60
    assert sum(s.endswith('.KS') for s in m.PANEL)==30
    assert a==b and len(a['rows'])==60
    assert all(r['state']=='EVALUATED' for r in a['rows'])
    assert not a['source_verified'] and not a['signal_authorized']
    assert len(m.canonical(a))<=m.MAX_BYTES
    h[m.PANEL[0]][days[-1]]=None
    c=m.prepare(h,days,now=now)
    assert a['input_sha256']!=c['input_sha256']
    assert c['rows'][0]['state']=='UNAVAILABLE'
    assert not c['rows'][0]['baseline']

def test_snapshot_rejects_panel_calendar_and_unknown_days(monkeypatch):
    h,days,now=fixture(monkeypatch)
    with pytest.raises(ValueError,match='INPUT_SCOPE'):m.prepare(dict(list(h.items())[1:]),days,now=now)
    with pytest.raises(ValueError,match='INPUT_CALENDAR'):m.prepare(h,days[:4]+days[5:],now=now)
    h[m.PANEL[0]]['20261210']=h[m.PANEL[0]][days[-1]]
    with pytest.raises(ValueError,match='FUTURE_OR_UNKNOWN_DAY'):m.prepare(h,days,now=now)

def test_schedule_requires_published_prior_day_and_preopen(monkeypatch):
    ds=[d.date() for d in pd.bdate_range(start='2026-11-30',periods=90)]
    monkeypatch.setattr(m,'get_krx_session_dates',lambda a,b:ds)
    monkeypatch.setattr(m,'get_krx_calendar',lambda d:SimpleNamespace(session_open=lambda s:SimpleNamespace(to_pydatetime=lambda:datetime.fromisoformat(s).replace(hour=9,tzinfo=m.KST))))
    now=datetime(2026,12,9,8,15,tzinfo=m.KST)
    assert m.schedule(now)[0]=='20261208'
    with pytest.raises(ValueError,match='NOT_PUBLISHED'):m.schedule(now.replace(hour=7))
    with pytest.raises(ValueError,match='ENTRY_ALREADY_OPEN'):m.schedule(now.replace(hour=9))
    with pytest.raises(ValueError,match='OUTSIDE_ENTRY_WINDOW'):m.schedule(now.replace(day=8))
