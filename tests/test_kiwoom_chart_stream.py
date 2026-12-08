from datetime import datetime
import pytest
from krx_publication import KST
import nova_kiwoom_chart_stream as m
NOW=datetime(2026,12,9,11,0,3,tzinfo=KST)
SESSION=dict(calendar_verified=True,is_open=True,day='2026-12-09',open_kst='09:00',close_kst='15:30')
SYMBOL='247540.KQ'
def event():
    return dict(type='0B',item='247540',values={'9081':'KRX','290':'2','20':'110000','10':'-105','16':'100','17':'+110','18':'-95','13':'1000'})

def test_full_daily_snapshot_from_native_fields():
    q=m.parse_event(event(),SYMBOL,NOW,SESSION)
    assert q['bar']==dict(open=100,high=110,low=95,close=105,volume=1000)
    assert q['partial'] and q['display_only'] and not q['signal_authorized'] and not q['orders_enabled']

def test_reject_other_venue_stale_geometry_and_identity():
    for field,value in [('9081','NXT'),('290','3'),('20','105950'),('20','110005'),('18','106'),('13','0')]:
        e=event();e['values'][field]=value
        with pytest.raises(ValueError):m.parse_event(e,SYMBOL,NOW,SESSION)
    with pytest.raises(ValueError):m.parse_event(event(),'000660.KS',NOW,SESSION)
    with pytest.raises(ValueError):m.parse_event(event(),SYMBOL,NOW,dict(SESSION,calendar_verified=False))

def test_monotonic_same_day_only():
    a=m.parse_event(event(),SYMBOL,NOW,SESSION)
    e=event();e['values'].update({'13':'1001','17':'111'})
    b=m.parse_event(e,SYMBOL,NOW,SESSION)
    assert m.advances(a,b) and not m.advances(a,a) and not m.advances(b,a)
    assert not m.advances(a,dict(b,day='2026-12-10'))

def test_disabled_default_conflict_and_date():
    e={k:'fixture' for k in ('NOVA_ACCESS_TOKEN','KIWOOM_APP_KEY','KIWOOM_APP_SECRET','DATABASE_URL','NOVA_KIWOOM_REGISTERED_IP')}
    e.update(NOVA_KIWOOM_CHART_WS_ENABLED='1',NOVA_KIWOOM_CHART_WS_DATE='2026-12-09')
    assert m.enabled(e,NOW)
    assert not m.enabled({},NOW)
    assert not m.enabled(dict(e,NOVA_KIWOOM_REMAINING_DATE='2026-12-09'),NOW)
    assert not m.enabled(dict(e,NOVA_KIWOOM_ON_DEMAND_ENABLED='1'),NOW)
    assert not m.enabled(e,NOW.replace(day=10))

def test_durable_admission_denial_precedes_provider(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    sent=[]
    async def send(q):sent.append(q)
    monkeypatch.setattr(m,'status',lambda *a:{'enabled':True})
    monkeypatch.setattr(m,'LAST_ATTEMPT',0.)
    monkeypatch.setattr(m,'admit',lambda *a:(None,'DAILY_BUDGET'))
    monkeypatch.setattr(m,'preflight',lambda *a:(_ for _ in ()).throw(AssertionError('no provider')))
    asyncio.run(m.relay(SimpleNamespace(send_json=send),SYMBOL))
    assert sent==[{'type':'unavailable','reason':'DAILY_BUDGET'}] and not m.BUSY.locked()
