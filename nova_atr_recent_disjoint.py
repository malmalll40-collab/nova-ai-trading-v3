"""Same-date, disjoint recent stock panel replay. No production or DB actions."""
import argparse,hashlib,json
from pathlib import Path
from collections import Counter,defaultdict
import nova_atr_reversal_research as a

def additional_panel(codes):
    ranked=sorted(set(codes),key=lambda s:(hashlib.sha256(('NOVA_ATR_REVERSAL_FIXED_V1:'+s).encode()).hexdigest(),s))
    if len(ranked)<200:raise ValueError('PANEL_SIZE')
    return set(ranked[100:200])

def run(root):
    # Restore original function even on malformed input. CLI-only replay.
    original=a.panel
    try:
        a.panel=additional_panel
        frames,days,idx,chosen,digests=a.recent(root)
    finally:a.panel=original
    if len(days)!=729 or days[0]!='20231127' or days[-1]!='20261125' or digests.get('NOVA_KRX_20231126_20261125.zip')!='b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753':raise ValueError('SOURCE_SCOPE')
    records=[];anchors=defaultdict(Counter)
    for m in a.MARKETS:
        for g in a.segments(frames[m],days):a.replay(g,{}, {},'2023-2026-extra',m,records,anchors)
    groups=defaultdict(list)
    for x in records:
        for k in [(x['market'],x['method']),('ALL',x['method']),(x['market'],x['anchor'][:4],x['method'])]:groups[k].append(x)
    return dict(state='EXPLORATORY_ONLY',independent_stock_panel=True,independent_dates=False,independent_holdout=False,signal_authorized=False,orders_enabled=False,source_sha256=digests,panel_size={m:len(chosen[m]) for m in a.MARKETS},observed_sessions=len(days),anchors={'/'.join(k):dict(v) for k,v in anchors.items()},results={'/'.join(k):a.summarize(v) for k,v in groups.items()})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    args.output.write_text(json.dumps(run(args.root),indent=2,allow_nan=False))
