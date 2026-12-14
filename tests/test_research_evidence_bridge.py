from itertools import product
import pytest
import nova_research_evidence_bridge as b


def fixture():
    native=dict(sessions=729,raw_rows=1995617,last='20261125',native_selections=dict(atr=493,energy=178,pro=90),pps_full_module_parity=False,rre_full_module_parity=False,full_live_5core=False,common=[])
    for m,g,r in product(b.MARKETS,(*b.REGIMES,'ALL'),b.RULES):
        base=r=='baseline'; n=100 if base else 60; clean=20 if base else 18
        native['common'].append(dict(market=m,regime=g,rule=r,signals=n,known=n,unknown=0,excluded=0,clean=clean,precision=100*clean/n,stress_mean=-1. if base else 1.,unknown_penalty=-1. if base else 1.))
    return dict(native=native,annual=dict(sessions=2450,last=20261125,rows=[{}]*840),amr=dict(trace=[dict(selected=None)]*36,selected_cells=0,abstained_cells=36),risk=dict(sessions=2450,last='20261125',annual_rows=[{}]*1260,trace=[dict(arm='parent')]*126,selected_cells=0,parent_cells=126))


def test_diagnostic_pass_never_promotes():
    out=b.review(fixture());assert out['diagnostic_passes']==72
    assert out['adoption']=='HOLD' and not out['registry_input_authorized'] and not out['signal_authorized']
    assert all(x['adoption']=='HOLD' for x in out['cells'])


def test_small_sample_and_unknown_are_not_positive_evidence():
    x=dict(known=8,unknown=1,unknown_penalty=-3.,precision=75.)
    assert set(b.triage(x,dict(precision=20.)))=={'INSUFFICIENT_KNOWN','INSUFFICIENT_COVERAGE','NONPOSITIVE_CONSERVATIVE_RETURN'}


def test_malformed_denominator_and_missing_cell():
    q=fixture();q['native']['common'][0]['signals']+=1
    with pytest.raises(ValueError,match='DENOMINATOR'):b.review(q)
    q=fixture();q['native']['common'].pop()
    with pytest.raises(ValueError,match='GRID'):b.review(q)


def test_modified_report_rejected(tmp_path):
    (tmp_path/b.SOURCES['native'][0]).write_text('{}')
    with pytest.raises(ValueError,match='HASH:native'):b.load(tmp_path)


def test_inconsistent_long_history_and_risk_counts():
    q=fixture();q['amr']['selected_cells']=1
    with pytest.raises(ValueError,match='AMR_COUNTS'):b.review(q)
    q=fixture();q['risk']['parent_cells']=125
    with pytest.raises(ValueError,match='RISK_COUNTS'):b.review(q)
