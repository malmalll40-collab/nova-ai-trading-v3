from datetime import date,datetime,timedelta
import copy
import nova_paper_depth_receipt as p
import nova_evolution_forward_contract as f

OPEN=datetime.fromisoformat("2026-12-11T09:00:00+09:00")
NOW=OPEN+timedelta(seconds=1)
SYMBOL="005930.KS"
SESSIONS=[date(2026,12,10),date(2026,12,11),date(2026,12,14),date(2026,12,15),
          date(2026,12,16),date(2026,12,17),date(2026,12,18)]
ROWS=[(OPEN.date(),NOW,OPEN,"b"*64,b"",NOW)]


def round_():
    return dict(entry_day=OPEN.date().isoformat(),batch_digest="b"*64,cohort_complete=True,
                arms={a:dict(candidates=[dict(market="KOSPI",code="005930",arm=a,
                 receipt_sha256="a"*64,observed_at="2026-12-11T08:40:00+09:00",
                 next_open_at=OPEN.isoformat(),reference=10000,atr=400)])
                for a in f.POLICY["arms"]})


def books():
    return {SYMBOL:dict(symbol=SYMBOL,exchange="KRX",symbol_verified=True,
                        exchange_verified=True,session_verified=True,
                        quantity_shares_verified=True,price_krw_verified=True,source_verified=True,
                        observed_at=NOW.isoformat(),reference_time=NOW.isoformat(),
                        bids=[dict(price=9700,shares=100)],
                        asks=[dict(price=9800,shares=3),dict(price=9900,shares=100)])}


def mock_bridge(monkeypatch,r=None):
    monkeypatch.setattr(p.bridge,"build",lambda *a:dict(rounds=[r or round_()]))


def freeze(b):
    return p.freeze(ROWS,SESSIONS,NOW,[],{},b)


def test_depth_receipt_deterministic_and_no_persistence_claim(monkeypatch):
    mock_bridge(monkeypatch)
    b=books()
    first=freeze(b)
    assert first["state"]=="RESEARCH_RECEIPT_READY" and first["selected_symbols"]==1
    assert first==freeze(b)
    assert first["db_write"] is False and first["persistence_verified"] is False
    assert first["execution_authorized"] is False and first["actual_fill_verified"] is False
    receipt=first["receipt"]
    assert p.verify(receipt,ROWS,SESSIONS,[],{},b)["state"]=="RECEIPT_MATCH"


def test_depth_receipt_rejects_tampering_even_with_recomputed_digest(monkeypatch):
    mock_bridge(monkeypatch)
    b=books();receipt=copy.deepcopy(freeze(b)["receipt"])
    receipt["preview"]["arms"]["breakout_next_open"]["preview_cost"]+=1
    receipt["receipt_sha256"]=f.digest({k:v for k,v in receipt.items() if k!="receipt_sha256"})
    assert p.verify(receipt,ROWS,SESSIONS,[],{},b)["state"]=="RECEIPT_BLOCKED"
    changed=books();changed[SYMBOL]["asks"][0]["shares"]+=1
    assert p.verify(freeze(b)["receipt"],ROWS,SESSIONS,[],{},changed)["state"]=="RECEIPT_BLOCKED"


def test_depth_receipt_missing_unverified_and_native_only_not_no_fill(monkeypatch):
    mock_bridge(monkeypatch)
    assert freeze({})["state"]=="BOOK_COVERAGE_BLOCKED"
    b=books();b[SYMBOL]["source_verified"]=False
    assert freeze(b)["state"]=="BOOK_VALIDATION_BLOCKED"
    b=books();b[SYMBOL]["asks"][0]={"price":9800,"quantity_native":3}
    assert freeze(b)["state"]=="BOOK_VALIDATION_BLOCKED"
    b=books();b[SYMBOL]["api_id"]="ka10004"
    assert freeze(b)["state"]=="BOOK_SCHEMA_BLOCKED"


def test_depth_receipt_0910_pilot_not_open_experiment(monkeypatch):
    mock_bridge(monkeypatch)
    assert p.freeze(ROWS,SESSIONS,OPEN+timedelta(minutes=10),[],{},books())["state"]=="OUTSIDE_PREVIEW_WINDOW"


def test_depth_receipt_missing_prior_round_blocks(monkeypatch):
    mock_bridge(monkeypatch)
    later=OPEN+timedelta(days=7)
    rows=[(later.date(),NOW,later,"b"*64,b"",NOW)]
    assert p.freeze(rows,SESSIONS,later+timedelta(seconds=1),[],{},books())["state"]=="MISSING_PRIOR_ROUND"


def test_depth_receipt_empty_and_incomplete_cohort(monkeypatch):
    monkeypatch.setattr(p.bridge,"build",lambda *a:dict(rounds=[]))
    assert p.freeze([],SESSIONS,NOW,[],{},{})["state"]=="NO_OBSERVATION_BATCHES"
    r=round_();r["cohort_complete"]=False;mock_bridge(monkeypatch,r)
    assert freeze(books())["state"]=="INCOMPLETE_COHORT"


def test_depth_receipt_complete_no_signal_distinguished_from_missing_books(monkeypatch):
    r=round_()
    for a in r["arms"].values():a["candidates"]=[]
    mock_bridge(monkeypatch,r)
    got=freeze({})
    assert got["state"]=="RESEARCH_RECEIPT_READY" and got["selected_symbols"]==0
    assert all(a["preview_cost"]==0 for a in got["receipt"]["preview"]["arms"].values())
