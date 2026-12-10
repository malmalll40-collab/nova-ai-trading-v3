from datetime import datetime,timedelta
import pytest
from krx_publication import KST
import nova_paper_kis_book_diagnostic as m

OPEN=datetime(2026,12,11,9,tzinfo=KST)
NOW=OPEN+timedelta(seconds=1)
SYMBOLS=["005930.KS","247540.KQ"]
def frame(code="005930",tm="090000",phase="0",tr=m.TR,count="001",prefix="0",cross=False):
    a=[str(70000+i*100) for i in range(1,11)]
    b=[str(70000-i*100) for i in range(10)]
    if cross:b[0]=a[0]
    fields=[code,tm,phase]+a+b+["10"]*20+["0"]*20
    assert len(fields)==63
    return "|".join([prefix,tr,count,"^".join(fields)])

def test_native_snapshot_is_not_execution_book():
    q=m.decode(frame(),SYMBOLS,NOW,OPEN,NOW)
    assert q["state"]=="KIS_NATIVE_BOOK_DIAGNOSTIC"
    assert q["symbol"]==SYMBOLS[0] and q["symbol_field_matched"] and q["krx_tr_matched"]
    assert q["bids"][0]==dict(price_native=70000,quantity_native=10)
    assert not q["source_verified"] and not q["quantity_shares_verified"]
    assert not q["execution_authorized"] and not q["orders_enabled"] and not q["db_write"]

@pytest.mark.parametrize("kw,state",[
    ({"code":"000660"},"SYMBOL_BLOCKED"),
    ({"tr":"H0NXASP0"},"FRAME_SCOPE_BLOCKED"),
    ({"count":"002"},"FRAME_SCOPE_BLOCKED"),
    ({"prefix":"1"},"FRAME_SCOPE_BLOCKED"),
    ({"phase":"1"},"PHASE_BLOCKED"),
    ({"tm":"085959"},"STALE_OR_FUTURE"),
    ({"tm":"090002"},"STALE_OR_FUTURE"),
    ({"cross":True},"CROSSED_BOOK")])
def test_scope_fail_closed(kw,state):
    assert m.decode(frame(**kw),SYMBOLS,NOW,OPEN,NOW)["state"]==state

def test_stale_window_and_exact_length():
    assert m.decode(frame(),SYMBOLS,NOW,OPEN,OPEN+timedelta(seconds=3))["state"]=="STALE_OR_FUTURE"
    assert m.decode(frame(),SYMBOLS,NOW,OPEN,OPEN+timedelta(seconds=61))["state"]=="OUTSIDE_WINDOW"
    assert m.decode(frame().rsplit("^",1)[0],SYMBOLS,NOW,OPEN,NOW)["state"]=="FIELD_COUNT_BLOCKED"

def test_complete_and_incomplete_cohorts_never_verified():
    x=m.cohort(SYMBOLS,[(frame(),NOW)],OPEN,NOW)
    assert x["missing_symbols"]==[SYMBOLS[1]]
    assert x["state"]=="NATIVE_COHORT_INCOMPLETE"
    x=m.cohort(SYMBOLS,[(frame(),NOW),(frame(),NOW),(frame(code="247540"),NOW)],OPEN,NOW)
    assert x["state"]=="NATIVE_COHORT_COMPLETE_UNVERIFIED" and x["matched_count"]==2
    assert x["rejected_frames"]==1 and x["all_books_verified"] is False
    assert x["execution_authorized"] is False

def test_caps_and_duplicate_symbol():
    assert m.cohort(SYMBOLS,[None]*301,OPEN,NOW)["state"]=="FRAME_CAP_BLOCKED"
    assert m.cohort(["005930.KS","005930.KQ"],[],OPEN,NOW)["state"]=="SYMBOL_SCOPE_BLOCKED"
