"""Pinned historical evidence index; never input to the paper freeze registry."""
import argparse
import hashlib
import json
import math
from pathlib import Path

SOURCES = {
    'native': ('nova_native_pps_core_rre_replay.json', '882fad90eda2ee9a0e8494b53434d3c68d45b09658259beacccd79af2fbabd3a', 'LOCAL_NATIVE_PPS_CORE_COMPOSITE_REPLAY'),
    'annual': ('nova_10year_opportunity_study.json', 'fad0228e21a101d8efe3d262a181f38eb803ff0afdbfc34a25294a20c22bec31', 'EXPLORATORY_10_YEAR_OPPORTUNITY_RESEARCH'),
    'amr': ('nova_adaptive_multiwindow_result.json', '6353296fe1ac2ccb38b28023db323f85bd01c0e51b09ab17399fa80c8840e610', 'ADAPTIVE_MULTIWINDOW_RESEARCH_ONLY'),
    'risk': ('nova_regime_veto_walk_result.json', 'f907f639d35ce49d67973673df84c3ba28908ca798e2c041dd3001c8afdad8a0', 'REGIME_VETO_WALK_RESEARCH_ONLY'),
}
MARKETS = ('KOSPI', 'KOSDAQ')
REGIMES = ('A', 'D', 'S')
RULES = ('baseline', 'atr_pps', 'energy_pps', 'pro_pps', 'historical_core_scope', 'core_pps', 'rre_union', 'strength_compression', 'midrange_reclaim', 'highrange_volume', 'floor_reversal', 'quiet_accumulation', 'relative_turn')


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def load(root):
    reports = {}
    for key, (name, pin, state) in SOURCES.items():
        path = Path(root) / name
        need(path.stat().st_size <= 2_000_000, 'SIZE')
        raw = path.read_bytes()
        need(hashlib.sha256(raw).hexdigest() == pin, 'HASH:' + key)
        d = json.loads(raw)
        need(d['state'] == state and d['independent_holdout'] is False and d['signal_authorized'] is False and d.get('orders_enabled', False) is False, 'SCOPE:' + key)
        reports[key] = d
    return reports


def triage(row, baseline):
    n, u = row['known'], row['unknown']
    reasons = []
    if n < 50:
        reasons.append('INSUFFICIENT_KNOWN')
    if not n+u or n/(n+u) < .95:
        reasons.append('INSUFFICIENT_COVERAGE')
    if row['unknown_penalty'] is None or row['unknown_penalty'] <= 0:
        reasons.append('NONPOSITIVE_CONSERVATIVE_RETURN')
    if row['precision'] is None or baseline['precision'] is None or row['precision'] <= baseline['precision']:
        reasons.append('NO_CLEAN_PRECISION_ADVANTAGE')
    return reasons


def review(reports):
    native, annual, amr, risk = (reports[k] for k in SOURCES)
    need((native['sessions'], native['raw_rows'], native['last']) == (729, 1995617, '20261125') and native['native_selections'] == dict(atr=493, energy=178, pro=90), 'NATIVE_SCOPE')
    need(all(native[k] is False for k in ('pps_full_module_parity','rre_full_module_parity','full_live_5core')), 'PARITY_SCOPE')
    need(annual['sessions'] == risk['sessions'] == 2450 and str(annual['last']) == str(risk['last']) == str(native['last']) and len(annual['rows']) == 840, 'HISTORY_SCOPE')
    need(len(amr['trace']) == 36 and amr['selected_cells'] == sum(x['selected'] is not None for x in amr['trace']) and amr['abstained_cells'] == 36-amr['selected_cells'], 'AMR_COUNTS')
    need(len(risk['annual_rows']) == 1260 and len(risk['trace']) == 126 and risk['selected_cells'] == sum(x['arm'] != 'parent' for x in risk['trace']) and risk['parent_cells'] == 126-risk['selected_cells'], 'RISK_COUNTS')
    rows = {}
    for x in native['common']:
        k = (x['market'], x['regime'], x['rule'])
        need(k not in rows, 'DUPLICATE')
        need(all(type(x[t]) is int and x[t]>=0 for t in ('signals','known','unknown','excluded','clean')), 'COUNTS')
        need(x['signals']==x['known']+x['unknown']+x['excluded'] and x['clean']<=x['known'], 'DENOMINATOR')
        for t in ('precision','stress_mean','unknown_penalty'):
            need(x[t] is None or (type(x[t]) in (float,int) and math.isfinite(x[t])), 'NUMERIC')
        n,u=x['known'],x['unknown']
        need((n==0)==(x['precision'] is None)==(x['stress_mean'] is None), 'KNOWN_SCOPE')
        if n: need(abs(x['precision']-100*x['clean']/n)<1e-8, 'PRECISION')
        expected=(n*(x['stress_mean'] or 0)-100*u)/(n+u) if n+u else None
        need((expected is None and x['unknown_penalty'] is None) or (expected is not None and x['unknown_penalty'] is not None and abs(expected-x['unknown_penalty'])<1e-8), 'UNKNOWN_PENALTY')
        rows[k]=x
    need(set(rows)=={(m,g,r) for m in MARKETS for g in (*REGIMES,'ALL') for r in RULES}, 'GRID')
    cells=[]
    for m in MARKETS:
        for g in REGIMES:
            base=rows[m,g,'baseline']
            for rule in RULES[1:]:
                x=rows[m,g,rule]
                need(all(x[t]<=base[t] for t in ('known','unknown','excluded','clean')), 'SUBSET')
                reasons=triage(x,base)
                cells.append(dict(market=m,regime=g,rule=rule,known=x['known'],unknown=x['unknown'],precision=x['precision'],conservative_return=x['unknown_penalty'],diagnostic_pass=not reasons,reasons=reasons,adoption='HOLD'))
    return dict(state='HISTORICAL_EVIDENCE_REVIEW_ONLY',sources={k:v[1] for k,v in SOURCES.items()},native_cells=len(cells),diagnostic_passes=sum(x['diagnostic_pass'] for x in cells),cells=cells,amr_selected=amr['selected_cells'],amr_review_cells=36,risk_selected=risk['selected_cells'],risk_review_cells=126,registered_candidates=0,future_observations_verified=0,registry_compatible=False,registry_input_authorized=False,registry_writes=False,independent_holdout=False,production_mutation=False,signal_authorized=False,orders_enabled=False,adoption='HOLD',next_gate='SEPARATE_TRUSTED_PROSPECTIVE_SIGNAL_RECEIPTS_REQUIRED')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root');a=p.parse_args()
    try:
        print(json.dumps(review(load(a.root)),allow_nan=False,indent=2))
    except (OSError,ValueError,KeyError,TypeError,OverflowError):
        print(json.dumps(dict(state='EVIDENCE_BLOCKED',adoption='HOLD',signal_authorized=False,orders_enabled=False)))
        raise SystemExit(1) from None
