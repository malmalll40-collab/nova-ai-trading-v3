from datetime import date,datetime,timedelta
import pytest
import nova_paper_depth_store as s

OP=datetime.fromisoformat("2026-12-11T09:00:00+09:00")
NOW=OP+timedelta(seconds=1)
ROWS=[(OP.date(),OP-timedelta(minutes=10),OP,"b"*64,b"",OP-timedelta(minutes=9))]
RECEIPT=dict(entry_day=OP.date().isoformat(),observed_at=NOW.isoformat(),batch_digest="b"*64)

def fixture(monkeypatch):
    monkeypatch.setattr(s.entry,"freeze",lambda *a:dict(state="RESEARCH_RECEIPT_READY",receipt=RECEIPT))
    monkeypatch.setattr(s.entry,"verify",lambda *a:dict(state="RECEIPT_MATCH"))
    return s.pack(ROWS,[],NOW,[],{},{})

def test_store_disabled_never_connects(monkeypatch):
    monkeypatch.setattr(s.entry,"freeze",lambda *a:pytest.fail("unexpected freeze"))
    with pytest.raises(ValueError,match="DISABLED"):
        s.persist("unused",ROWS,[],NOW,[],{},{})

def test_store_canonical_readback(monkeypatch):
    day,op,obs,parent,h,raw=fixture(monkeypatch)
    row=(day,op,obs,parent,h,raw,NOW+timedelta(seconds=2))
    assert s.read_batch(row,ROWS,[],[],{})==dict(receipt=RECEIPT,books={})

def test_store_tampered_late_or_wrong_parent_rejected(monkeypatch):
    day,op,obs,parent,h,raw=fixture(monkeypatch)
    for row,err in [
        ((day,op,obs,parent,h,raw+b"x",NOW),"DIGEST"),
        ((day,op,obs,parent,h,raw,NOW+timedelta(seconds=11)),"CLOCK_OR_LATE"),
        ((day,op,obs,"c"*64,h,raw,NOW),"SCOPE")]:
        with pytest.raises(ValueError,match=err):
            s.read_batch(row,ROWS,[],[],{})
    monkeypatch.setattr(s.entry,"verify",lambda *a:dict(state="RECEIPT_BLOCKED"))
    with pytest.raises(ValueError,match="RECEIPT"):
        s.read_batch((day,op,obs,parent,h,raw,NOW),ROWS,[],[],{})

def test_store_requires_complete_entry_and_original_window(monkeypatch):
    fixture(monkeypatch)
    with pytest.raises(ValueError,match="ENTRY_WINDOW"):
        s.pack(ROWS,[],OP+timedelta(seconds=61),[],{}, {})
    monkeypatch.setattr(s.entry,"freeze",lambda *a:dict(state="BOOK_COVERAGE_BLOCKED"))
    with pytest.raises(ValueError,match="ENTRY_NOT_READY"):
        s.pack(ROWS,[],NOW,[],{}, {})

def test_store_audit_uses_only_recomputed_entry(monkeypatch):
    import nova_paper_depth_exit_replay as exit_
    day,op,obs,parent,h,raw=fixture(monkeypatch)
    calls=[]
    def audit(*a):
        calls.append(a);return dict(state="PENDING_MATURITY")
    monkeypatch.setattr(exit_,"evaluate",audit)
    row=(day,op,obs,parent,h,raw,NOW)
    assert s.audit(row,ROWS,{},[],NOW,[],{})["state"]=="PENDING_MATURITY"
    assert calls[0][0]==RECEIPT and calls[0][-1]=={}
