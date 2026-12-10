from datetime import datetime,timedelta
import pytest
import nova_paper_live_exit_journal as m
from test_paper_live_exit_state import OPEN,book,pos

def seed():
    return dict(entry_day="2026-12-11",entry_digest="b"*64,arm=m.f.POLICY["arms"][0],
        symbol="005930.KS",position=pos())

def test_record_partial_exit_replay_and_close():
    s=seed();ds=[OPEN.date()];now=OPEN+timedelta(seconds=5)
    a=m.next_record(s,s["position"],book(8500,4),now,ds)
    assert a["state"]=="EXIT_RECORD_READY"
    later=now+timedelta(seconds=1)
    b=m.next_record(s,a["payload"]["position"],book(10000,10,6),later,ds)
    rows=[(1,a["digest"],a["packed"],now),(2,b["digest"],b["packed"],later)]
    q=m.replay(s,rows,ds,later)
    assert q["position_closed"] and q["record_count"]==2
    assert q["closed_pnl_krw"]==b["closed_pnl_krw"]
    assert not q["continuous_monitoring_verified"] and not q["orders_enabled"]

def test_idle_quotes_do_not_create_fake_evidence():
    s=seed();ds=[OPEN.date()]
    q=m.next_record(s,s["position"],book(10000),OPEN+timedelta(seconds=5),ds)
    assert q["state"]=="NO_STATE_CHANGING_EXIT"
    assert "packed" not in q

def test_record_tamper_gap_and_late_storage():
    s=seed();ds=[OPEN.date()];now=OPEN+timedelta(seconds=5)
    a=m.next_record(s,s["position"],book(8500,4),now,ds)
    for rows in ([(2,a["digest"],a["packed"],now)],
                 [(1,"0"*64,a["packed"],now)],
                 [(1,a["digest"],a["packed"],now+timedelta(seconds=11))]):
        with pytest.raises(ValueError):m.replay(s,rows,ds,now+timedelta(seconds=12))

def test_replayed_quote_cannot_be_used_twice():
    s=seed();ds=[OPEN.date()];now=OPEN+timedelta(seconds=5)
    a=m.next_record(s,s["position"],book(8500,4),now,ds)
    q=m.next_record(s,a["payload"]["position"],book(8500,4),now,ds)
    assert q["state"]=="DUPLICATE_OR_OLDER_QUOTE"

def test_scope_rejects_outside_session_and_horizon():
    s=seed()
    with pytest.raises(ValueError):m.scope(s,[OPEN.date()],OPEN-timedelta(seconds=1))
    days=[OPEN.date()+timedelta(days=i) for i in (0,3,4,5,6,7)]
    with pytest.raises(ValueError):m.scope(s,days,OPEN+timedelta(days=7))
    op,close,h=m.scope(s,days[:5],OPEN+timedelta(days=6,hours=6,minutes=29,seconds=30))
    assert h and op<close

def test_seed_uses_verified_parent_entry_and_arm_identity(monkeypatch):
    s=seed();arm=s["arm"]
    arms={a:dict(candidates=[]) for a in m.f.POLICY["arms"]}
    arms[arm]["candidates"]=[dict(symbol=s["symbol"],receipt_sha256="a"*64,filled=10,notional=100000,fee=300)]
    monkeypatch.setattr(m.entry,"read_batch",lambda *args:dict(receipt=dict(observed_at=OPEN.isoformat(),
        entry_day=s["entry_day"],preview=dict(arms=arms))))
    parent_arms={a:dict(candidates=[]) for a in m.f.POLICY["arms"]}
    parent_arms[arm]["candidates"]=[dict(receipt_sha256="a"*64,atr=500)]
    monkeypatch.setattr(m.bridge,"build",lambda *args:dict(rounds=[dict(entry_day=s["entry_day"],arms=parent_arms)]))
    out=m.seed((None,None,None,None,"b"*64),[],[OPEN.date()],[],{})
    assert out[(arm,s["symbol"])]==s
    arms[arm]["candidates"][0]["fee"]=301
    with pytest.raises(ValueError):m.seed((None,None,None,None,"b"*64),[],[OPEN.date()],[],{})
