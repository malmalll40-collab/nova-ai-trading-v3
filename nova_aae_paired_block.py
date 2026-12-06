"""Exploratory paired moving-block uncertainty on the selected-walk input.
Research only: never changes a ledger, signal, threshold or live strategy.
"""
import argparse,json,math,random,statistics
from pathlib import Path
from collections import defaultdict
from nova_aae_selected_walk import replay,picks,score,LANES,BASE

BLOCKS=(10,20)
DRAWS=1000
MIN_SESSIONS=100
SEED=20261206

def stress(rows,lane):
    return sum(-100. if x['outcome'] is None else x['outcome']['stress']
               for row in rows for x in picks(row,lane))

def interval(values,block):
    n=len(values)
    if n<MIN_SESSIONS or n<block*5:return None
    rng=random.Random(SEED+block)
    sums=[sum(values[i:i+block]) for i in range(n-block+1)]
    tail=n%block
    tails=[sum(values[i:i+tail]) for i in range(n-tail+1)] if tail else []
    draws=[]
    for _ in range(DRAWS):
        total=sum(sums[rng.randrange(len(sums))] for _ in range(n//block))
        if tail:total+=tails[rng.randrange(len(tails))]
        draws.append(total/n)
    draws.sort()
    return [draws[24],draws[974]]

def assess(rows,days):
    # Existing replay validates common dates, both markets, nested lanes, and
    # maturity. It does not authenticate the source calendar or outcomes.
    trace=replay(rows,days)
    if len(trace)!=len(rows):raise ValueError('trace coverage')
    by=defaultdict(list)
    for r in rows:by[r['day']].append(r)
    dates=sorted(by)
    if not dates or any(len(by[d])!=2 for d in dates):raise ValueError('paired market coverage')
    b=score(rows,BASE)
    result={}
    for lane in LANES[1:]:
        a=score(rows,lane)
        # Match both markets on the same session, including deliberate
        # abstentions; preserve the established four slots per session.
        values=[(stress(by[d],lane)-stress(by[d],BASE))/4 for d in dates]
        mean=statistics.fmean(values)
        if not math.isclose(mean,a['slot_stress']-b['slot_stress'],abs_tol=1e-10,rel_tol=1e-10):raise ValueError('slot parity')
        intervals={str(block):interval(values,block) for block in BLOCKS}
        enough=a['known']>=50 and a['signal_days']>=30 and a['n']>0 and a['known']/a['n']>=.95
        state='INSUFFICIENT_SAMPLE' if not enough or any(v is None for v in intervals.values()) else 'POSITIVE_BOTH_BLOCK_LENGTHS' if all(v[0]>0 for v in intervals.values()) else 'UNCERTAIN_EFFECT'
        result[lane]=dict(state=state,paired_mean_delta_pp=mean,known=a['known'],signal_days=a['signal_days'],block_intervals_pp=intervals,live_promotion_authorized=False)
    return dict(version='NOVA-AAE-PAIRED-BLOCK-V1',first_day=dates[0],last_day=dates[-1],sessions=len(dates),baseline=BASE,baseline_known=b['known'],draws=DRAWS,block_lengths=list(BLOCKS),nominal_interval_pct=95,seed=SEED,results=result,
                retrospective_only=True,source_authenticated=False,multiple_testing_adjusted=False,independent_future_verified=False,live_promotion_authorized=False,orders_enabled=False)

def main():
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    src=json.loads(Path(a.input).read_text(encoding='utf-8'))
    report=assess(src['rows'],src['days'])
    with Path(a.out).open('x',encoding='utf-8') as f:json.dump(report,f,allow_nan=False,indent=2)
if __name__=='__main__':main()
