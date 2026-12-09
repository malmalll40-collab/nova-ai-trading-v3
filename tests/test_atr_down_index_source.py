import hashlib
from datetime import datetime
import pandas as pd
import pytest
import nova_atr_down_index_source as m

def test_pinned_seed_requires_exact_bytes_and_two_markets(monkeypatch):
    days=pd.date_range("2023-01-01",periods=729).strftime("%Y%m%d").tolist()
    raw=("day,market,close\n"+"".join(f"{d},{market},100\n" for d in days for market in m.MARKETS)).encode()
    monkeypatch.setattr(m,"SEED_SHA",hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(m,"DATE_SHA",hashlib.sha256(",".join(days).encode()).hexdigest())
    assert len(m.seed(raw,days)["KOSPI"])==729
    with pytest.raises(ValueError,match="INDEX_SEED_HASH"):
        m.seed(raw+b" ",days)

def test_index_append_rejects_gap_and_tampered_bundle(monkeypatch):
    initial={k:{"20261125":100.} for k in m.MARKETS}
    rows=[("20261126",b"bad","a"*64,10,{"index_close":{"KOSPI":99,"KOSDAQ":98}},None)]
    def fail(*a):
        raise ValueError("BUNDLE_HASH")
    monkeypatch.setattr(m.src,"unpack",fail)
    with pytest.raises(ValueError,match="INDEX_ARCHIVE_GAP"):
        m.append_verified(initial,["20261126","20261127"],rows,datetime.now())
    with pytest.raises(ValueError,match="BUNDLE_HASH"):
        m.append_verified(initial,["20261126"],rows,datetime.now())
    monkeypatch.setattr(m.src,"unpack",lambda row,*a:({},m.src.d.BASE_COUNTS,row[2]))
    out,proof=m.append_verified(initial,["20261126"],rows,datetime.now())
    assert out["KOSPI"]["20261126"]==99 and proof==[["20261126","a"*64]]
    assert "20261126" not in initial["KOSPI"]

def test_prior_window_ignores_current_and_future():
    days=pd.date_range("2026-01-01",periods=30).strftime("%Y%m%d").tolist()
    index={d:100+i for i,d in enumerate(days)}
    expected=list(range(104,125))
    assert m.prior_window(index,days,days[25])==expected
    index[days[25]]=9999
    assert m.prior_window(index,days,days[25])==expected
    del index[days[20]]
    with pytest.raises(ValueError,match="INDEX_WINDOW_GAP"):
        m.prior_window(index,days,days[25])

def test_entry_scope_and_market_specific_windows(monkeypatch):
    days=pd.date_range("2026-01-01",periods=30).strftime("%Y%m%d").tolist()
    prefix=pd.DataFrame({"day":days[22:26]})
    index={"KOSPI":{d:100+i for i,d in enumerate(days)},"KOSDAQ":{d:200+i for i,d in enumerate(days)}}
    monkeypatch.setattr(m.down,"candidates",lambda g,i,a,b:(a,b))
    assert m.evaluate(prefix,0,"KOSDAQ",index,days,days[26])==(list(range(201,222)),list(range(205,226)))
    with pytest.raises(ValueError,match="INDEX_ENTRY_SCOPE"):
        m.evaluate(prefix,0,"KOSDAQ",index,days,days[27])
