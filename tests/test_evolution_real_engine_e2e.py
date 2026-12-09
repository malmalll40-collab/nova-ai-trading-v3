"""Exercise real candidate masks, segments, publication and maturity paths.
Synthetic OHLCV only: no provider, archive connection, future receipt write or evidence.
"""
from datetime import date,datetime,time
from zoneinfo import ZoneInfo
import pandas as pd
import pytest
import nova_evolution_forward_batch as b
import nova_evolution_forward_contract as f
import nova_evolution_forward_outcomes as o
from nova_atr_reviewed_calendar import reviewed_sessions
KST=ZoneInfo("Asia/Seoul")

def scenario(monkeypatch,*,fill=False):
    ds=list(reviewed_sessions(date(2026,7,1),date(2026,12,23)))
    j=ds.index(f.ANCHOR)
    days=[d.strftime("%Y%m%d") for d in ds]
    assert j>=66 and j+5<len(days)
    chosen={m:[m+"A",m+"B",m+"C"] for m in b.PANEL_SHA}
    def verify(m,codes):
        assert sorted(codes)==sorted(chosen[m])
    # Only panel identity is synthetic. No patch of actual masks, segment logic,
    # calendar, publication, entry/exit calculation or batch validation.
    monkeypatch.setattr(b,"verify_panel",verify)
    monkeypatch.setattr(f,"verify_panel",verify)
    frames={}
    for m in chosen:
        parts=[]
        for code in chosen[m][:2]:
            g=pd.DataFrame(dict(day=days,code=code,open=100.,high=101.,low=99.,close=100.,vol=1000.,shares=10000.))
            if code.endswith("A"):
                g.loc[j-1,["open","high","low","close","vol"]]=[100.,104.,99.,103.,1500.]
                g.loc[j:j+4,["open","high","low","close"]]=[104.,108.,103.,107.]
                if fill:g.loc[j,"low"]=100.
            g["delta"]=g.close.diff().fillna(0.)
            g["cap"]=g.close*g.shares
            parts.append(g.iloc[:j+5].copy())
        frames[m]=pd.concat(parts,ignore_index=True)
    prefix={m:g[g.day.isin(days[:j])].copy() for m,g in frames.items()}
    idx={m:dict.fromkeys(days[:j],100.) for m in chosen}
    now=datetime.combine(ds[j],time(8,40),KST)
    opening=datetime.combine(ds[j],time(9),KST)
    source=[[d,"a"*64] for d in days[:j] if d>"20261125"]
    hashes=source+[[d,"b"*64] for d in days[j:j+5]]
    after=datetime.combine(ds[j+5],time(8,45),KST)
    times={d:(now if d in {x[0] for x in source} else after) for d,h in hashes}
    return prefix,idx,ds,now,opening,chosen,source,frames,hashes,times,after

@pytest.mark.parametrize("fill",[False,True])
def test_real_engine_panel_observation_and_mature_outcome(monkeypatch,fill):
    prefix,idx,ds,now,opening,chosen,source,frames,hashes,times,after=scenario(monkeypatch,fill=fill)
    q=b.prepare(prefix,idx,ds,now,opening,chosen,source)
    _,_,raw,h=b.validate(q)
    assert o.read_batch((opening.date(),now,opening,h,raw,now))==q
    for m,r in q["reports"].items():
        assert r["panel_count"]==3 and r["unavailable"]==[m+"C"]
        a,z=r["receipts"]
        assert a["code"]==m+"A" and a["arms"]==f.POLICY["arms"] and a["regime"]=="S"
        assert z["code"]==m+"B" and z["arms"]==[]
        assert a["atr"]==pytest.approx(31/14)
    pending=o.replay(q,frames,ds,now,hashes,times,now)
    assert len(pending)==6 and all(v["status"]=="pending" for v in pending)
    rows=o.replay(q,frames,ds,after,hashes,times,now)
    s=o.summarize(rows)
    assert len(rows)==6
    want=100*(107*.997/(104*1.003)-1)
    for arm in ("breakout_next_open","side_release_next_open"):
        assert s[arm]["resolved"]==2 and s[arm]["mean_net_pct"]==pytest.approx(want)
    limit=s["breakout_limit_half_atr"]
    if fill:
        assert limit["resolved"]==2 and limit["mean_net_pct"]==pytest.approx(100*(107*.997/((103-.5*31/14)*1.003)-1))
    else:
        assert limit["no_fill"]==2 and limit["resolved"]==0 and limit["mean_net_pct"] is None

def test_real_engine_bear_regime_and_changed_source_block(monkeypatch):
    prefix,idx,ds,now,opening,chosen,source,frames,hashes,times,after=scenario(monkeypatch)
    # Lagged index decline changes the actual regime classification without
    # changing the price breakout. A sideways-only signal must disappear.
    for m,v in idx.items():
        for i,d in enumerate(v):v[d]=100.-.3*i
    q=b.prepare(prefix,idx,ds,now,opening,chosen,source)
    for m,r in q["reports"].items():
        a=r["receipts"][0]
        assert a["regime"]=="D" and a["arms"]==f.POLICY["arms"][:2]
    revised=[*hashes];revised[0]=[revised[0][0],"c"*64]
    with pytest.raises(ValueError,match="SOURCE_REVISION_OR_LATE"):
        o.replay(q,frames,ds,after,revised,times,now)


def test_regime_audit_coverage_and_paired_no_fill(monkeypatch):
    prefix,idx,ds,now,opening,chosen,source,frames,hashes,times,after=scenario(monkeypatch)
    q=b.prepare(prefix,idx,ds,now,opening,chosen,source)
    rows=o.replay(q,frames,ds,after,hashes,times,now)
    audit=o.regime_summary(rows,[q])
    for m,c in audit["coverage"].items():
        assert c["panel_slots"]==3 and c["unavailable"]==1
        assert c["regimes"]["S"]=={"covered":2,"signal_slots":1}
        assert audit["by_market_regime"][m]["S"]["paired_entry"]["limit_no_fill"]==1
    p=audit["paired_entry_all"]
    assert p["events"]==2 and p["complete_pairs"]==2 and p["both_filled"]==0 and p["limit_no_fill"]==2
    assert p["limit_minus_open_complete_opportunity_mean_pp"]==pytest.approx(-100*(107*.997/(104*1.003)-1))
    assert p["limit_minus_open_filled_mean_pp"] is None
    assert not audit["signal_authorized"]

def test_regime_audit_pending_and_filled(monkeypatch):
    prefix,idx,ds,now,opening,chosen,source,frames,hashes,times,after=scenario(monkeypatch,fill=True)
    q=b.prepare(prefix,idx,ds,now,opening,chosen,source)
    z=o.replay(q,frames,ds,now,hashes,times,now)
    p=o.regime_summary(z,[q])["paired_entry_all"]
    assert p["pending"]==2 and p["complete_pairs"]==0
    assert p["limit_minus_open_complete_opportunity_mean_pp"] is None
    z=o.replay(q,frames,ds,after,hashes,times,now)
    p=o.regime_summary(z,[q])["paired_entry_all"]
    assert p["both_filled"]==2 and p["limit_minus_open_filled_mean_pp"]>0
    assert p["limit_minus_open_complete_opportunity_mean_pp"]==p["limit_minus_open_filled_mean_pp"]

def test_regime_audit_unknown_and_missing_row_block(monkeypatch):
    prefix,idx,ds,now,opening,chosen,source,frames,hashes,times,after=scenario(monkeypatch)
    q=b.prepare(prefix,idx,ds,now,opening,chosen,source)
    frames["KOSPI"]=frames["KOSPI"][frames["KOSPI"].day!=max(frames["KOSPI"].day)]
    rows=o.replay(q,frames,ds,after,hashes,times,now)
    p=o.regime_summary(rows,[q])["paired_entry_all"]
    assert p["unknown_pairs"]==1 and p["complete_pairs"]==1
    with pytest.raises(ValueError,match="OUTCOME_COVERAGE"):o.regime_summary(rows[:-1],[q])
    rows[0]=dict(rows[0],regime="D")
    with pytest.raises(ValueError,match="OUTCOME_COVERAGE"):o.regime_summary(rows,[q])

def test_regime_audit_empty():
    audit=o.regime_summary([],[])
    assert all(x["panel_slots"]==0 for x in audit["coverage"].values())
    assert audit["paired_entry_all"]["events"]==0
    assert audit["paired_entry_all"]["limit_minus_open_complete_opportunity_mean_pp"] is None


def test_paper_bridge_preserves_real_receipt_arms_and_missing_slots(monkeypatch):
    import nova_paper_evolution_bridge as p
    prefix,idx,ds,now,opening,chosen,source,frames,hashes,times,after=scenario(monkeypatch)
    q=b.prepare(prefix,idx,ds,now,opening,chosen,source)
    _,_,raw,h=b.validate(q)
    row=(opening.date(),now,opening,h,raw,now)
    r=p.build([row],ds,after,hashes,times)
    assert r["state"]=="CANDIDATES_RESEARCH_ONLY" and r["observed_batches"]==1
    rd=r["rounds"][0];assert rd["covered"]==4 and rd["unavailable"]==2 and not rd["cohort_complete"]
    a,c=f.POLICY["arms"][:2]
    assert rd["arms"][a]["eligible"]==2 and rd["arms"][a]["no_signal"]==2
    assert [x["receipt_sha256"] for x in rd["arms"][a]["candidates"]]==[x["receipt_sha256"] for x in rd["arms"][c]["candidates"]]
    assert not r["orders_enabled"] and not r["execution_authorized"] and not r["ranking_authorized"]

def test_paper_bridge_rejects_tampered_late_and_duplicate_receipts(monkeypatch):
    import nova_paper_evolution_bridge as p
    prefix,idx,ds,now,opening,chosen,source,frames,hashes,times,after=scenario(monkeypatch)
    q=b.prepare(prefix,idx,ds,now,opening,chosen,source)
    _,_,raw,h=b.validate(q);row=(opening.date(),now,opening,h,raw,now)
    with pytest.raises(ValueError,match="BATCH_DIGEST"):
        p.build([(opening.date(),now,opening,"0"*64,raw,now)],ds,after,hashes,times)
    revised=[["20261126","c"*64] if x[0]=="20261126" else x for x in hashes]
    with pytest.raises(ValueError,match="SOURCE_REVISION_OR_LATE"):
        p.build([row],ds,after,revised,times)
    late=dict(times);late[source[0][0]]=after
    with pytest.raises(ValueError,match="SOURCE_REVISION_OR_LATE"):
        p.build([row],ds,after,hashes,late)
    with pytest.raises(ValueError,match="OVERLAP"):
        p.build([row,row],ds,after,hashes,times)

def test_paper_bridge_no_observations_no_fake_candidates(monkeypatch):
    import nova_paper_evolution_bridge as p
    prefix,idx,ds,now,opening,chosen,source,frames,hashes,times,after=scenario(monkeypatch)
    r=p.build([],ds,after,hashes,times)
    assert r["state"]=="NO_OBSERVATION_BATCHES" and r["rounds"]==[] and not r["ranking_authorized"]

def _paper_portfolio_fixture(monkeypatch,fill=False,complete=True):
    prefix,idx,ds,now,opening,chosen,source,frames,hashes,times,after=scenario(monkeypatch,fill=fill)
    if complete:
        for m in chosen:chosen[m]=chosen[m][:2]
    q=b.prepare(prefix,idx,ds,now,opening,chosen,source)
    _,_,raw,h=b.validate(q)
    row=(opening.date(),now,opening,h,raw,now)
    return row,frames,ds,now,after,source,hashes,times

@pytest.mark.parametrize("fill",[False,True])
def test_paper_portfolio_uses_persisted_preopen_receipts_whole_shares(monkeypatch,fill):
    import nova_paper_evolution_portfolio as p
    from nova_paper_league_rounds import _quantity
    from nova_paper_cloud_ledger import fee
    row,frames,ds,now,after,source,hashes,times=_paper_portfolio_fixture(monkeypatch,fill=fill)
    r=p.evaluate([row],frames,ds,after,hashes,times)
    assert r["state"]=="COMPLETE_RESEARCH" and r["rounds"][0]["state"]=="SETTLED_RESEARCH"
    n=_quantity(2000000,104,30);pnl=n*(107-104)-fee(n*104,30)-fee(n*107,30)
    assert r["arms"]["breakout_next_open"]["cash"]==10000000+2*pnl
    assert r["arms"]["side_release_next_open"]["cash"]==10000000+2*pnl
    l=r["arms"]["breakout_limit_half_atr"]
    if fill:assert l["filled"]==2 and l["cash"]>r["arms"]["breakout_next_open"]["cash"]
    else:assert l["no_fill"]==2 and l["cash"]==10000000
    assert not r["orders_enabled"] and not r["ranking_authorized"] and not r["independent_performance_verified"]

def test_paper_portfolio_pending_and_empty_have_no_performance(monkeypatch):
    import nova_paper_evolution_portfolio as p
    row,frames,ds,now,after,source,hashes,times=_paper_portfolio_fixture(monkeypatch)
    r=p.evaluate([row],frames,ds,now,hashes,times)
    assert r["rounds"][0]["state"]=="PENDING" and r["comparison_order"]==[]
    assert all(x["net_pct"] is None for x in r["arms"].values())
    r=p.evaluate([],frames,ds,now,hashes,times)
    assert r["state"]=="NO_OBSERVATION_BATCHES" and r["comparison_order"]==[]

def test_paper_portfolio_incomplete_panel_blocks_all_accounts(monkeypatch):
    import nova_paper_evolution_portfolio as p
    row,frames,ds,now,after,source,hashes,times=_paper_portfolio_fixture(monkeypatch,complete=False)
    r=p.evaluate([row],frames,ds,after,hashes,times)
    assert r["rounds"][0]["state"]=="UNAVAILABLE_PANEL" and r["comparison_order"]==[]
    assert all(x["cash"]==10000000 and x["net_pct"] is None for x in r["arms"].values())

def test_paper_portfolio_missing_archive_or_path_blocks_comparison(monkeypatch):
    import nova_paper_evolution_portfolio as p
    row,frames,ds,now,after,source,hashes,times=_paper_portfolio_fixture(monkeypatch)
    day=hashes[-1][0]
    r=p.evaluate([row],frames,ds,after,hashes[:-1],{k:v for k,v in times.items() if k!=day})
    assert r["rounds"][0]["state"]=="MISSING_OUTCOME_ARCHIVE"
    frames["KOSPI"]=frames["KOSPI"][frames["KOSPI"].day!=day]
    r=p.evaluate([row],frames,ds,after,hashes,times)
    assert r["rounds"][0]["state"]=="UNKNOWN_SELECTED_PATH" and r["comparison_order"]==[]

def test_paper_portfolio_rounding_does_not_credit_limit_touch():
    import nova_paper_evolution_portfolio as p
    g=pd.DataFrame(dict(code=["A"],day=["20261211"],open=[104.],low=[101.],close=[107.]))
    q=dict(code="A",arm="breakout_limit_half_atr",reference=103.,atr=3.)
    assert p.selected_fill(q,dict(status="resolved"),g,["20261211"])=={"status":"no_fill_rounded"}

def test_paper_league_report_compact_empty_and_mature(monkeypatch):
    import nova_paper_league_report as r
    row,frames,ds,now,after,source,hashes,times=_paper_portfolio_fixture(monkeypatch)
    empty=r.evaluate([],None,None,None,None,None)
    assert empty["observed_batches"]==0 and all(v["net_pct"] is None and v["round_end_mdd_pct"] is None for v in empty["arms"].values())
    got=r.evaluate([row],frames,ds,after,hashes,times)
    assert got["state"]=="COMPLETE_RESEARCH" and got["arms"]["breakout_next_open"]["rounds"]==1
    assert got["arms"]["breakout_next_open"]["net_pct"]>0
    assert got["comparison_order"]==[] and not got["ranking_authorized"]
    assert "outcomes" not in got["round_status"][0] and "trajectory" not in got["arms"]["breakout_next_open"]

def test_paper_league_report_failure_isolated(monkeypatch):
    import nova_paper_league_report as r
    import nova_paper_evolution_portfolio as p
    def blocked(*a,**k):raise ValueError("SECRET_SENTINEL")
    monkeypatch.setattr(p,"evaluate",blocked)
    got=r.evaluate([1],None,None,None,None,None)
    assert got["state"]=="PAPER_REPORT_BLOCKED" and got["error_type"]=="ValueError"
    assert "SECRET_SENTINEL" not in str(got) and not got["orders_enabled"]

def test_paper_league_replay_selected_receipts_matches_full(monkeypatch):
    row,frames,ds,now,after,source,hashes,times=_paper_portfolio_fixture(monkeypatch)
    q=o.read_batch(row)
    full=o.replay(q,frames,ds,after,hashes,times,now)
    chosen={full[0]["receipt_sha256"]}
    selected=o.replay(q,frames,ds,after,hashes,times,now,selected_receipts=chosen)
    assert selected==[v for v in full if v["receipt_sha256"] in chosen]
    assert o.replay(q,frames,ds,after,hashes,times,now,selected_receipts=set())==[]


def test_paper_regime_attribution_reconciles_real_replay(monkeypatch):
    import nova_paper_league_report as report
    row,frames,ds,now,after,source,hashes,times=_paper_portfolio_fixture(monkeypatch,fill=True)
    got=report.evaluate([row],frames,ds,after,hashes,times)
    assert got["state"]=="COMPLETE_RESEARCH"
    for arm,values in got["regime_attribution"].items():
        assert sum(v["pnl_krw"] for v in values.values())==got["arms"][arm]["cash"]-10000000
        assert sum(v["filled"] for v in values.values())==got["arms"][arm]["filled"]
        assert sum(v["fees_krw"] for v in values.values())==got["arms"][arm]["fees"]
        assert all(v["win_pct"] is None for v in values.values() if not v["filled"])


def test_paper_regime_attribution_empty_pending_and_incomplete(monkeypatch):
    import nova_paper_league_report as report
    row,frames,ds,now,after,source,hashes,times=_paper_portfolio_fixture(monkeypatch,complete=False)
    for got in (report.empty(),report.evaluate([row],frames,ds,now,hashes,times),
                report.evaluate([row],frames,ds,after,hashes,times)):
        assert all(v["selected"]==0 and v["win_pct"] is None
                   for arm in got["regime_attribution"].values() for v in arm.values())


def test_paper_regime_attribution_rejects_inconsistent_pnl(monkeypatch):
    import nova_paper_evolution_portfolio as p
    import nova_paper_league_report as report
    row,frames,ds,now,after,source,hashes,times=_paper_portfolio_fixture(monkeypatch)
    result=p.evaluate([row],frames,ds,after,hashes,times)
    result["arms"]["breakout_next_open"]["cash"]+=1
    with pytest.raises(ValueError,match="ATTRIBUTION_PNL"):
        report.compact(result)
