from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from nova_program_flow_isolation import research_features

DAYS = ("20261127","20261130","20261201","20261202","20261203")
NOW = datetime(2026,12,7,5,tzinfo=ZoneInfo("Asia/Seoul"))

def fixtures():
    rows = [dict(dt=d,stex_tp="KRX",prm_buy_qty="100",prm_sell_qty="200",
                 prm_netprps_qty="--100",prm_buy_amt="100",prm_sell_amt="200",
                 prm_netprps_amt="--100",cur_prc="1010000",trde_qty="1000")
            for d in DAYS]
    refs = {d:dict(low=990000,high=1020000,close=1000000,volume=1000,
                   turnover=1000000000) for d in DAYS}
    return rows,refs

def run(rows,refs,decision=NOW):
    return research_features(rows,refs,sessions=DAYS,observed_at=NOW,decision_at=decision)

def test_price_isolation_and_double_minus():
    rows,refs=fixtures()
    result=run(rows,refs)
    assert result["provider_price_quarantined"]
    assert result["price_mismatch_sessions"] == list(DAYS)
    assert result["volume_mismatch_sessions"] == []
    assert result["native_net_qty_5d"] == -500
    assert result["native_net_amount_5d"] == -500
    assert result["candidate_scale_consistent"]
    assert result["cross_source_turnover_ratio"] is None
    assert not result["live_promotion_authorized"]
    for row in rows:
        row["cur_prc"]="1000000"
    second=run(rows,refs)
    assert not second["provider_price_quarantined"]
    assert second["native_net_qty_5d"] == result["native_net_qty_5d"]
    assert not second["program_data_verified"]

def test_no_lookahead():
    rows,refs=fixtures()
    with pytest.raises(ValueError,match="LOOKAHEAD"):
        run(rows,refs,NOW.replace(hour=4))

def test_accounting_rejected():
    rows,refs=fixtures()
    rows[0]["prm_netprps_amt"]="--99"
    with pytest.raises(ValueError,match="ACCOUNTING"):
        run(rows,refs)

def test_mixed_exchange_and_missing_reference_rejected():
    rows,refs=fixtures()
    rows[0]["stex_tp"]="NXT"
    with pytest.raises(ValueError,match="DATE_OR_EXCHANGE"):
        run(rows,refs)
    rows,refs=fixtures()
    del refs[DAYS[0]]
    with pytest.raises(ValueError,match="REFERENCE_COVERAGE"):
        run(rows,refs)
