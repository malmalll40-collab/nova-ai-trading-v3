"""Offline ATR retest regime and concentration audit; fixed historical replay."""
import argparse,hashlib,json,re
from pathlib import Path
from collections import defaultdict,Counter
import nova_atr_reversal_research as a
import nova_atr_retest_filters as f
SOURCE_SHA='65f04eed245d764cde4cbf8ac42e1a6b775ee6895dffdc80f873b459f0b1af81'
DATE_SHA='e59b8bbaf336f637bc99179608cca53834309ce07345c5918fdfe5e91295cfc6'
REGIME_SHA={'KOSDAQ':'57edd7bda0db2a6f285ec59682d854e478d456f62c44d84852a53de474bc75df','KOSPI':'6e04e4bd8f4adb778fec1aef699f76ce774df1b274935c25e88b8e9912249999'}
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def decode(seed,days):
    if seed.get('source_sha256')!=SOURCE_SHA or seed.get('date_sha')!=DATE_SHA or len(days)!=729 or days!=sorted(set(days)) or sha(','.join(days))!=DATE_SHA or set(seed['markets'])!=set(REGIME_SHA):raise ValueError('INDEX_SCOPE')
    out={}
    for m,v in seed['markets'].items():
        parts=v['rle'].split(',')
        if not all(re.fullmatch(r'[XUDS][1-9][0-9]{0,2}',s) for s in parts):raise ValueError('RLE')
        r=''.join(x[0]*int(x[1:]) for x in parts)
        if len(r)!=len(days) or sha(r)!=REGIME_SHA[m] or v['sha']!=REGIME_SHA[m]:raise ValueError('REGIME_DIGEST')
        out[m]=dict(zip(days,r))
    return out

def summarize(rows):
    q=a.summarize(rows);done=[x for x in rows if 'net' in x];by=defaultdict(list)
    for x in done:by[(x['market'],x['code'])].append(x['stress'])
    n=len(done);total=sum(x['stress'] for x in done);u=q['states'].get('UNKNOWN_EXIT',0)
    q.update(unique_stocks=len(by),loss_le_10_pct=100*sum(x['net']<=-10 for x in done)/n if n else None,largest_stock_share_pct=100*max(map(len,by.values()))/n if n else None,worst_leave_one_stock_stress_pct=min(((total-sum(v))/(n-len(v)) for v in by.values() if n>len(v)),default=None),stress_unknown_exit_at_minus_100_pct=(total-100*u)/(n+u) if n+u else None)
    return q

def run(root,seed):
    old=a.panel
    try:a.panel=lambda codes:set(f.ranked(codes)[:300]);frames,days,idx,chosen,digests=a.recent(root)
    finally:a.panel=old
    if digests.get('NOVA_KRX_20231126_20261125.zip')!='b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753':raise ValueError('STOCK_DIGEST')
    reg=decode(seed,days);records=[];anchors=defaultdict(Counter)
    for m in a.MARKETS:
        if len(chosen[m])!=300:raise ValueError('PANEL_SIZE')
        first=set(f.ranked(chosen[m])[:200])
        for g in a.segments(frames[m],days):f.replay(g,m,'original400' if g.code.iloc[0] in first else 'new200',records,anchors)
        print('replayed',m,len(records),flush=True)
    groups=defaultdict(list)
    for x in records:
        method=x['method']
        if method not in ('confirm','retest_next_open','retest_confirm'):continue
        for filt in ('base','strength','all_three') if method!='confirm' else ('base',):
            if not x['flags'][filt]:continue
            state=reg[x['market']][x['anchor']]
            for label in ('ALL','regime/'+state,'year/'+x['anchor'][:4],'panel/'+x['panel'],'market/'+x['market'],'market/'+x['market']+'/regime/'+state,'panel/'+x['panel']+'/regime/'+state):groups[(label,method,filt)].append(x)
    return dict(state='EXPLORATORY_ONLY',source_sha256=digests,index_seed_sha256=SOURCE_SHA,regime_sha256=REGIME_SHA,observed_sessions=len(days),panel_size={m:len(chosen[m]) for m in a.MARKETS},regime_counts={m:dict(Counter(v.values())) for m,v in reg.items()},regime_basis='prior_20_session_index_return_on_anchor_day',independent_calendar_verified=False,independent_holdout=False,adjusted_prices_verified=False,signal_authorized=False,orders_enabled=False,provider_calls=0,results={'/'.join(k):summarize(v) for k,v in groups.items()})
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--seed',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args();args.output.write_text(json.dumps(run(args.root,json.loads(args.seed.read_text())),indent=2,allow_nan=False))
