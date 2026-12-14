"""Offline opportunity distributions, never a live or independent performance claim."""
import argparse
import json
from pathlib import Path

import pandas as pd
from nova_dual_signal_research import opportunities
import nova_composite_discovery as cd


def blocks(selected):
    """Enter equal-weight baskets next open, wait for day-five close before reuse.

    No selection by subsequent availability. A missing selected outcome or unequal
    weight adjustment invalidates the basket path. Only close-to-close settlement
    drawdown is reported; intrahold equity drawdown is not observable here.
    """
    equity = peak = 1.0
    trough = 0.0
    streak = longest = rounds = 0
    next_signal = -1
    for seq, cohort in selected.loc[~selected.excluded].groupby("seq", sort=True):
        if seq < next_signal:
            continue
        if not cohort.known.all():
            return None
        change = float(cohort.net.mean())
        equity *= 1 + change / 100
        peak = max(peak, equity)
        trough = min(trough, equity / peak - 1)
        streak = streak + 1 if change < 0 else 0
        longest = max(longest, streak)
        rounds += 1
        next_signal = seq + 5
    return dict(rounds=rounds, settlement_mdd_pct=100*trough,
                consecutive_negative_baskets=longest) if rounds else None


def distribution(frame, mask):
    result = cd.stats(frame, mask)
    selected = frame.loc[mask]
    known = selected[selected.known]
    net = known.net
    gains, losses = net[net > 0], -net[net < 0]
    result.update(
        mean_net_pct=float(net.mean()) if len(net) else None,
        median_net_pct=float(net.median()) if len(net) else None,
        win_pct=100*float((net > 0).mean()) if len(net) else None,
        adverse_5_pct=100*float((known.mae <= -5).mean()) if len(net) else None,
        profit_factor=float(gains.sum()/losses.sum()) if len(losses) else None,
        payoff_ratio=float(gains.mean()/losses.mean()) if len(gains) and len(losses) else None,
        signal_days=int(selected.day.nunique()), eligible_days=int(frame.day.nunique()),
        basket=blocks(selected))
    return result


def evaluate(cal, frames):
    cd.need(len(cal)==2450 and cal[0]=='20161128' and cal[-1]=='20261125'
            and sorted(set(cal))==list(cal) and set(frames)==set(cd.MARKETS), 'SCOPE')
    rows=[]
    for market, raw in frames.items():
        f=opportunities(cal,raw)
        windows={'all':f,'older':f[f.period=='older'],'recent':f[f.period=='recent'],
                 'last12m':f[f.day>'20251125'],'last6m':f[f.day>'20260525']}
        windows.update({year: part for year, part in f.groupby(f.day.str[:4])})
        for period, sample in windows.items():
            for regime in ('ALL','A','D','S'):
                x=sample if regime=='ALL' else sample[sample.regime==regime]
                for rule, mask in cd.masks(x).items():
                    rows.append(dict(market=market,period=period,regime=regime,
                                     rule=rule,**distribution(x,mask)))
    return dict(first=cal[0], last=cal[-1], sessions=len(cal), fixed_cohort=200,
                regime='lagged panel median proxy', horizon=5, cost_bps_side=30,
                stress_bps_side=50, independent_holdout=False, adjusted_verified=False,
                orders_enabled=False, signal_authorized=False, adoption='HOLD', rows=rows)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('annual')
    parser.add_argument('recent')
    parser.add_argument('output')
    args=parser.parse_args()
    report=evaluate(*cd.load(args.annual,args.recent))
    Path(args.output).write_text(json.dumps(report,allow_nan=False), encoding='utf-8')
