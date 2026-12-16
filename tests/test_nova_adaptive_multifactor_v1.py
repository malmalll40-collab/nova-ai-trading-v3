import numpy as np
import pandas as pd
import pytest
import nova_adaptive_multifactor_v1 as m
from pathlib import Path


def calendar(n=420):
    return pd.bdate_range("2023-11-27",periods=n).strftime("%Y%m%d").tolist()


def make_stocks(days):
    close=np.arange(1000,1000+len(days),dtype=float)
    return pd.DataFrame(dict(day=days,code="fixture",open=close-1,high=close+10,
        low=close-10,close=close,vol=1000000,delta=1,shares=1000000,cap=close*1000000))


def make_index(days):
    return {market:dict(zip(days,np.linspace(1000,1200,len(days)))) for market in m.MARKETS}


def test_causal_features_keep_unknown_after_gap():
    days=calendar(120)
    raw=make_stocks(days)
    ix=make_index(days)
    complete=m.build_panel({k:raw.copy() for k in m.MARKETS},ix,days)
    # A later gap cannot change already-known decision features.
    broken=raw.loc[raw.day.ne(days[90])].copy()
    result=m.build_panel({k:broken.copy() for k in m.MARKETS},ix,days)
    for market in m.MARKETS:
        a=complete.loc[complete.market.eq(market)&complete.seq.eq(88)].iloc[0]
        b=result.loc[result.market.eq(market)&result.seq.eq(88)].iloc[0]
        np.testing.assert_allclose(a[list(m.FEATURES)].to_numpy(float),b[list(m.FEATURES)].to_numpy(float))
        assert np.isfinite(a.net) and np.isnan(b.net)


def model_rows(days):
    records=[]
    for market in m.MARKETS:
        for i,day in enumerate(days):
            for j in range(6):
                values={f:((i*7+j*13+k*3)%23-11)/50 for k,f in enumerate(m.FEATURES)}
                ret=2*values["ret20"]+j*.1
                records.append(dict(values,day=day,seq=i,market=market,regime="A" if i%2 else "S",code=str(j),
                    net=ret,stress=ret-.4))
    return pd.DataFrame(records)


def test_training_labels_must_mature_strictly_before_block():
    days=calendar()
    rows=model_rows(days)
    start=220
    a=m.training(rows,start)
    assert a.seq.max()+m.HORIZON<start
    changed=rows.copy()
    changed.loc[changed.seq+m.HORIZON>=start,"net"]=999.
    b=m.training(changed,start)
    pd.testing.assert_frame_equal(a,b)


def test_walk_forward_matched_market_days_and_research_only():
    days=calendar()
    rows=model_rows(days)
    result=m.evaluate(rows,days)
    assert result["state"]=="HISTORICAL_EXPLORATORY_ONLY"
    assert result["matched_market_days"]==360
    assert result["evaluation_last"]==days[-6]
    assert not result["signal_authorized"] and not result["orders_enabled"] and not result["db_write"]
    assert not result["native_nova_comparison_verified"] and not result["external_factors_verified"]
    assert all(x["selected"]==360 for x in result["results"]["ALL/ALL"].values())
    assert all(np.isfinite(w) for f in result["training_weights"] for w in f["standardized_return_weights"].values())


def test_unknown_penalty_and_short_history_guard():
    q=m.metrics(pd.DataFrame(dict(net=[2.,np.nan],stress=[1.,np.nan],prob=[.7,.9])))
    assert q["selected"]==2 and q["unknown"]==1 and q["coverage_pct"]==50
    assert q["unknown_penalized_stress_pct"]==-49.5
    with pytest.raises(ValueError,match="HISTORY_TOO_SHORT"):
        m.evaluate(pd.DataFrame(),calendar(100))


def test_research_workflow_explicit_main_readonly_scope():
    raw=(Path(__file__).resolve().parents[1]/".github/workflows/nova-adaptive-multifactor-research.yml").read_text()
    assert "schedule:" not in raw and "pull_request:" not in raw
    assert "github.ref == 'refs/heads/main'" in raw and "github.run_attempt == 1" in raw
    assert "secrets.NOVA_ATR_SOURCE_READ_DSN" in raw and "_WRITER_DSN" not in raw
    assert "persist-credentials: false" in raw
    assert "path: ${{ runner.temp }}/nova-adaptive-multifactor-summary.json" in raw
