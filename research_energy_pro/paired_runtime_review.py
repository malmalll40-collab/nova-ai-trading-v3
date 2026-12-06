"""Paired static-lane analysis from the existing PPS historical replay.
Compare against the frozen AAE aggregate scope; never publish new signals.
"""
import math,statistics
from nova_aae_paired_block import interval,BLOCKS,DRAWS
FIRST='20240701'
LAST='20261118'
SESSIONS=580
# Previously verified AAE review ledger and ATR reference, 2024-07-01 through 2026-11-18.
REFERENCE={'atr':(487,1.9206175278055087,56.05749486652977,0.),
'energy':(178,2.8339883342723,58.98876404494382,.11334547575766403),
'pro':(90,3.678485019403155,63.333333333333336,.05019620337884605),
'atr_pps':(51,6.544473315401279,80.3921568627451,.013290563193905897),
'energy_pps':(25,6.8654482385271764,88.,-.009924053669378347),
'pro_pps':(15,8.478245976874165,93.33333333333333,-.027740350111100855)}

def assess(rows,days,source_sha):
    if days!=sorted(set(days)):raise ValueError('calendar')
    scope=[d for d in days[:-5] if FIRST<=d<=LAST]
    if len(scope)!=SESSIONS or scope[0]!=FIRST or scope[-1]!=LAST:raise ValueError('review scope')
    x=rows[rows.day.isin(scope)]
    per={}
    for key in REFERENCE:
        lane=key.removesuffix('_pps')
        q=x[x.lane.eq(lane)]
        if key.endswith('_pps'):q=q[q.pps.eq(True)]
        known=q[q.net_pct.notna()]
        if not all(math.isfinite(float(y)) for y in known.net_pct) or not all(math.isfinite(float(y)) for y in known.stress_pct):raise ValueError('invalid outcome')
        if q.groupby('day').size().gt(2).any():raise ValueError('daily cap')
        daily=(q.assign(value=q.stress_pct.where(q.net_pct.notna(),-100.)).groupby('day').value.sum().reindex(scope,fill_value=0.)/4).tolist()
        per[key]=dict(known=len(known),n=len(q),signal_days=int(q.day.nunique()),
                      mean_net_pct=float(known.net_pct.mean()) if len(known) else None,
                      win_pct=100*float(known.net_pct.gt(0).mean()) if len(known) else None,daily=daily)
    baseline=per['atr']['daily'];out={}
    for key,a in per.items():
        values=[p-b for p,b in zip(a.pop('daily'),baseline)]
        mean=statistics.fmean(values)
        n,m,w,g=REFERENCE[key]
        parity=a['known']==n and all(y is not None and math.isclose(y,z,rel_tol=1e-8,abs_tol=1e-8) for y,z in ((a['mean_net_pct'],m),(a['win_pct'],w),(mean,g)))
        ranges={str(k):interval(values,k) for k in BLOCKS}
        enough=a['known']>=50 and a['signal_days']>=30 and a['n']>0 and a['known']/a['n']>=.95
        state='INSUFFICIENT_SAMPLE' if not enough else 'POSITIVE_BOTH_BLOCK_LENGTHS' if all(v is not None and v[0]>0 for v in ranges.values()) else 'UNCERTAIN_EFFECT'
        out[key]=dict(a,paired_mean_delta_pp=mean,reference_aggregate_parity=parity,block_intervals_pp=ranges,state=state)
    match=all(a['reference_aggregate_parity'] for a in out.values())
    return dict(version='NOVA-AAE-PAIRED-RUNTIME-V1',source_sha256=source_sha,first_day=FIRST,last_day=LAST,sessions=len(scope),reference_aggregate_parity=match,
                state='REVIEW_MATCHED_AGGREGATES' if match else 'REVIEW_REFERENCE_MISMATCH',results=out,
                draws=DRAWS,block_lengths=list(BLOCKS),retrospective_only=True,
                full_reference_path_identity_verified=False,source_inventory_independently_verified=False,multiple_testing_adjusted=False,independent_future_verified=False,live_promotion_authorized=False,orders_enabled=False)
