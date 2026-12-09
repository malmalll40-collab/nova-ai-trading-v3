import pytest
from nova_paper_execution_model import freeze
from nova_paper_league_rounds import evaluate

A=["open","limit"]
D=["2026-12-09","2026-12-10","2026-12-11"]
T="2026-12-09T01:00:00+00:00"
S=["000660.KS","005930.KS"]
def round_(days=D,t=T):
    common=dict(observed_at=t,signal_day=days[0],entry_day=days[1],sessions=days,stop=90,target=120,hold=2,buy_bps=30,sell_bps=30)
    p=freeze(**common,kind="next_open",limit=None)
    l=freeze(**common,kind="next_limit",limit=100)
    return dict(entry_day=days[1],sessions=days,observed_at=t,signal_day=days[0],symbols=S,plans={"open":{S[0]:p,S[1]:None},"limit":{S[0]:l,S[1]:None}})
def bars(days=D):
    return {S[0]:{days[1]:dict(open=105,high=115,low=101,close=110),days[2]:dict(open=110,high=119,low=109,close=115)}}
def run(r,b,cut=D[-1],**kw):
    return evaluate(arms=A,rounds=r,bars=b,completed_through=cut,hold=2,max_positions=2,**kw)
def test_equal_capital_actual_shares_cost_and_no_fill():
    x=run([round_()],bars());o=x["arms"]["open"];l=x["arms"]["limit"]
    assert x["state"]=="COMPLETE_RESEARCH" and x["comparison_order"]==["open","limit"]
    assert o["cash"]>10000000 and o["fees"]>0 and o["filled"]==1 and l["cash"]==10000000 and l["no_fill"]==1
    assert not x["ranking_authorized"] and not x["orders_enabled"]
def test_pending_and_empty_never_rank():
    x=run([round_()],bars(),D[1]);assert x["comparison_order"]==[] and x["arms"]["open"]["pending"]==1
    assert run([],{})["comparison_order"]==[]
def test_missing_price_or_signal_evidence_blocks_all_cash_updates():
    x=run([round_()],{});assert x["comparison_order"]==[] and all(s["cash"]==10000000 for s in x["arms"].values())
    r=round_();r["plans"]["limit"][S[1]]="UNAVAILABLE";x=run([r],bars())
    assert x["arms"]["limit"]["unknown"]==1 and x["arms"]["open"]["rounds"]==0
def test_missing_arm_slot_and_policy_mutation_rejected():
    r=round_();del r["plans"]["limit"][S[1]]
    with pytest.raises(ValueError,match="SLOT_COVERAGE"):run([r],bars())
    r=round_();r["plans"]["open"][S[0]]["buy_bps"]=0
    with pytest.raises(ValueError,match="PLAN_SCOPE"):run([r],bars())
def test_overlap_rejected_and_nonoverlap_compounds():
    with pytest.raises(ValueError,match="OVERLAP"):run([round_(),round_()],bars())
    d=["2026-12-14","2026-12-15","2026-12-16"]
    r=round_(d,"2026-12-14T01:00:00+00:00")
    b=bars();b[S[0]].update(bars(d)[S[0]])
    x=run([round_(),r],b,d[-1])
    assert x["arms"]["open"]["rounds"]==2 and x["arms"]["open"]["cash"]>run([round_()],bars())["arms"]["open"]["cash"]
def test_round_end_drawdown_not_daily_mdd():
    b=bars();b[S[0]][D[1]]["low"]=89
    x=run([round_()],b)
    assert x["arms"]["open"]["round_end_mdd_pct"]<0 and x["policy"]["drawdown"]=="ROUND_END_ONLY_NOT_DAILY_MDD"
