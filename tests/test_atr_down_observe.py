from datetime import date,datetime,timedelta
import pandas as pd
import pytest
import nova_atr_down_observe as m
from krx_publication import KST

def setup(monkeypatch):
    anchor=m.base.FIRST_ANCHOR
    ds=[anchor+timedelta(days=i-144) for i in range(150)]
    now=datetime.combine(ds[-1],datetime.min.time(),tzinfo=KST).replace(hour=8)
    opening=now.replace(hour=9)
    days=[d.strftime("%Y%m%d") for d in ds[:-1]]
    idx={market:{day:100. for day in days} for market in m.ix.MARKETS}
    hashes=[[d.strftime("%Y%m%d"),"a"*64] for d in ds[:-1] if d>m.src.BASE]
    monkeypatch.setattr(m.base,"verify_panel",lambda *a:None)
    monkeypatch.setattr(m,"latest_published",lambda *a:ds[-2])
    return ds,now,opening,days,idx,hashes

def test_empty_panel_is_not_complete_review(monkeypatch):
    ds,now,opening,days,idx,hashes=setup(monkeypatch)
    q=m.observe(pd.DataFrame(),ds,now,opening,"KOSPI",["X"],idx,hashes)
    assert q["rows"]==[] and q["eligible_history_count"]==0
    assert q["unverified_or_insufficient_count"]==400 and not q["complete_panel_review"]
    assert q["state"]=="DOWN_ATR_PREVIEW_ONLY" and not q["signal_authorized"]

def test_missing_and_future_index_block(monkeypatch):
    ds,now,opening,days,idx,hashes=setup(monkeypatch)
    with pytest.raises(ValueError,match="SOURCE_PREFIX"):
        m.observe(pd.DataFrame(),ds,now,opening,"KOSPI",["X"],idx,hashes[:-1])
    idx["KOSPI"][ds[-1].strftime("%Y%m%d")]=100.
    with pytest.raises(ValueError,match="INDEX_PREFIX"):
        m.observe(pd.DataFrame(),ds,now,opening,"KOSPI",["X"],idx,hashes)

def test_preopen_deadline(monkeypatch):
    ds,now,opening,days,idx,hashes=setup(monkeypatch)
    with pytest.raises(ValueError,match="OBSERVATION_WINDOW"):
        m.observe(pd.DataFrame(),ds,opening,opening,"KOSPI",["X"],idx,hashes)

def test_candidate_receipt_binds_source_and_policy(monkeypatch):
    ds,now,opening,days,idx,hashes=setup(monkeypatch)
    g=pd.DataFrame(dict(day=days,code=["X"]*len(days),open=100.,high=102.,low=98.,
                        close=100.,vol=100.,delta=0.,shares=10,cap=1000.))
    def evaluate(prefix,i,market,index,calendar,entry):
        assert i==144 and entry==ds[-1].strftime("%Y%m%d")
        return [dict(rule=m.down.RULES[1],anchor=days[i],signal_day=days[-1],
                     policy_sha256=m.down.POLICY_SHA,signal_authorized=False,
                     orders_enabled=False)]
    monkeypatch.setattr(m.ix,"evaluate",evaluate)
    q=m.observe(g,ds,now,opening,"KOSPI",["X"],idx,hashes)
    assert q["eligible_history_count"]==1 and len(q["rows"])==1
    r=q["rows"][0]
    assert r["source_sha256"]==q["source_sha256"] and r["receipt_sha256"]==m.base.receipt_hash(r)
    assert r["policy_sha256"]==m.down.POLICY_SHA
