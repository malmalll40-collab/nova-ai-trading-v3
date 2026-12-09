from datetime import date,datetime,timedelta
import copy
import pytest
import nova_paper_depth_coordinator as m
import nova_evolution_forward_batch as batch
import nova_evolution_forward_contract as f

OP=datetime.fromisoformat("2026-12-11T09:00:00+09:00")
PREP=OP-timedelta(minutes=20)
STORED=PREP+timedelta(seconds=1)
PLAN_TIME=OP-timedelta(minutes=10)
NOW=OP+timedelta(seconds=1)
DS=[date(2026,12,d) for d in (10,11,14,15,16,17,18)]
DAYS=[["20261210","a"*64]]
TIMES={"20261210":PREP-timedelta(minutes=5)}

def inputs(monkeypatch,*,missing=False,signal=True):
    # Synthetic panel membership only. Real batch validation, digest, bridge,
    # receipt builder and book simulation remain active.
    monkeypatch.setattr(batch,"verify_panel",lambda *a:None)
    archive=f.digest(dict(history=batch.STOCK_SHA,days=DAYS))
    reports={}
    for market in ("KOSPI","KOSDAQ"):
        code="005930" if market=="KOSPI" else "123456"
        arms=f.POLICY["arms"][:] if signal and market=="KOSPI" else []
        x=dict(policy_sha256=f.POLICY_SHA,archive_sha256=archive,market=market,code=code,
               signal_day="20261210",entry_day="20261211",observed_at=PREP.isoformat(),
               next_open_at=OP.isoformat(),close=10000.,atr=400.,regime="A",arms=arms,
               prefix_rows=66,prefix_sha256="b"*64,signal_authorized=False,orders_enabled=False,
               caller_clock_and_archive_verified_here=False)
        x["receipt_sha256"]=f.receipt_hash(x)
        missing_codes=["000001"] if missing and market=="KOSPI" else []
        reports[market]=dict(receipts=[x],unavailable=missing_codes,panel_count=1+len(missing_codes))
    q=dict(state="EVOLUTION_PREPARED_RESEARCH_ONLY",policy_sha256=f.POLICY_SHA,
           archive_sha256=archive,source_days=DAYS,prepared_at=PREP.isoformat(),
           entry_open=OP.isoformat(),entry_day="2026-12-11",asof="2026-12-10",
           reports=reports,signal_authorized=False,orders_enabled=False,
           independent_observation_verified=False)
    _,_,raw,h=batch.validate(q)
    return ([(OP.date(),PREP,OP,h,raw,STORED)],DS,DAYS,TIMES)

def plan(i):
    rows,ds,days,times=i
    return m.make_plan(rows,ds,PLAN_TIME,OP,days,times)

def books():
    return {"005930.KS":dict(symbol="005930.KS",exchange="KRX",symbol_verified=True,
            exchange_verified=True,session_verified=True,quantity_shares_verified=True,
            price_krw_verified=True,source_verified=True,observed_at=NOW.isoformat(),
            reference_time=NOW.isoformat(),bids=[dict(price=9700,shares=100)],
            asks=[dict(price=9800,shares=100),dict(price=9900,shares=100)])}

def test_coordinator_real_bridge_and_receipt(monkeypatch):
    i=inputs(monkeypatch)
    p=plan(i)
    assert p["state"]=="PLAN_READY" and p["symbols"]==["005930.KS"]
    calls=[]
    def persist(*a,**k):
        calls.append((a,k))
        assert m.receipt.freeze(*a[1:])["state"]=="RESEARCH_RECEIPT_READY"
        return dict(state="DEPTH_EVIDENCE_READBACK_OK")
    monkeypatch.setattr(m.store,"persist",persist)
    assert m.submit("unused",p,i,books(),enabled=True,clock=lambda:NOW)["state"]=="DEPTH_EVIDENCE_READBACK_OK"
    assert len(calls)==1 and calls[0][1]=={"enabled":True}

def test_coordinator_before_anchor_missing_parent_and_incomplete(monkeypatch):
    i=inputs(monkeypatch)
    assert m.make_plan([],DS,PLAN_TIME-timedelta(days=1),OP-timedelta(days=1),[],{})["state"]=="BEFORE_FIRST_ENTRY"
    assert m.make_plan([],DS,PLAN_TIME,OP,DAYS,TIMES)["state"]=="WAITING_PARENT_OBSERVATION"
    assert plan(inputs(monkeypatch,missing=True))["state"]=="INCOMPLETE_COHORT"

def test_coordinator_refuses_disabled_late_tamper_missing_and_unverified(monkeypatch):
    i=inputs(monkeypatch);p=plan(i)
    monkeypatch.setattr(m.store,"persist",lambda *a,**k:pytest.fail("unexpected write"))
    assert m.submit("unused",p,i,books())["state"]=="DISABLED"
    assert m.submit("unused",p,i,books(),enabled=True,clock=lambda:OP+timedelta(seconds=61))["state"]=="OUTSIDE_ENTRY_WINDOW"
    bad=dict(p,symbols=[])
    assert m.submit("unused",bad,i,{},enabled=True,clock=lambda:NOW)["state"]=="PLAN_MISMATCH"
    assert m.submit("unused",p,i,{},enabled=True,clock=lambda:NOW)["state"]=="BOOK_COVERAGE_BLOCKED"
    z=books();z["005930.KS"]["source_verified"]=False
    assert m.submit("unused",p,i,z,enabled=True,clock=lambda:NOW)["state"]=="BOOK_VALIDATION_BLOCKED"

def test_coordinator_no_signal_cohort_and_uncertain_write_not_retried(monkeypatch):
    i=inputs(monkeypatch,signal=False);p=plan(i)
    assert p["symbols"]==[]
    calls=[]
    def persist(*a,**k):
        calls.append(1);raise RuntimeError("possibly committed")
    monkeypatch.setattr(m.store,"persist",persist)
    got=m.submit("unused",p,i,{},enabled=True,clock=lambda:NOW)
    assert got["state"]=="WRITE_OR_READBACK_UNCERTAIN" and got["db_write"] is None and calls==[1]

def test_coordinator_source_revision_blocks_real_bridge(monkeypatch):
    rows,ds,days,times=inputs(monkeypatch)
    with pytest.raises(ValueError,match="SOURCE_REVISION_OR_LATE"):
        m.make_plan(rows,ds,PLAN_TIME,OP,[["20261210","c"*64]],times)
