"""Read-only exploratory frozen-ATR reversal replay; never live signal or order code."""
import argparse,gzip,hashlib,json,zipfile
from pathlib import Path
from collections import Counter,defaultdict
import numpy as np
import pandas as pd
MARKETS=('KOSPI','KOSDAQ')
COLS=['BAS_DD','ISU_CD','TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','TDD_CLSPRC','ACC_TRDVOL','CMPPREVDD_PRC','LIST_SHRS','MKTCAP']
NAMES=['day','code','open','high','low','close','vol','delta','shares','cap']
METHODS=('limit','next_open','confirm','confirm_rs','confirm_split')
STEP,WATCH,CONFIRM,HOLD,WARMUP=40,10,3,20,145

def outcome(g,e,entry,stop,target,mid=None,intraday=False):
    remaining=1.; proceeds=0.; first=False
    for j in range(e,e+HOLD):
        if j>=len(g):return None
        o,h,l,c=g[j,:4]
        # Opening price is known first; otherwise ambiguous bars use stop first.
        if o<=stop:return (proceeds+remaining*o)/entry,'STOP',first
        if not (intraday and j==e):
            if mid is not None and not first and o>=mid:
                proceeds+=.5*mid;remaining-=.5;first=True
            if o>=target:return (proceeds+remaining*target)/entry,'TARGET',first
        if l<=stop:return (proceeds+remaining*stop)/entry,'STOP',first
        # An intraday limit fill cannot claim a high potentially preceding entry.
        if not (intraday and j==e):
            if mid is not None and not first and h>=mid:
                proceeds+=.5*mid;remaining-=.5;first=True
            if h>=target:return (proceeds+remaining*target)/entry,'TARGET',first
        if j==e+HOLD-1:return (proceeds+remaining*c)/entry,'TIME',first
    raise AssertionError('unreachable')

def replay(df,reg,ir,period,market,records,anchors):
    if len(df)<WARMUP:return
    g=df[['open','high','low','close','vol']].to_numpy(float);c=df.close;prev=c.shift()
    atr=pd.concat([df.high-df.low,(df.high-prev).abs(),(df.low-prev).abs()],axis=1).max(axis=1).rolling(14,min_periods=14).mean().to_numpy()
    ret=c.pct_change(20,fill_method=None).to_numpy();vr=(df.vol/df.vol.shift().rolling(20).mean()).to_numpy()
    delta=c.diff();u=delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean();d=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean();rsi=(100-100/(1+u/d.replace(0,np.nan))).where(d.ne(0),np.where(u>0,100,50)).to_numpy()
    days=df.day.to_numpy();seq=df.seq.to_numpy();code=df.code.iloc[0]
    for i in range(WARMUP-1,len(df)):
        if seq[i]%STEP or not np.isfinite(atr[i]) or not 0<atr[i]/g[i,3]<=.1:continue
        ref=g[i,3];a=atr[i];s=ref-2*a;t=ref+3*a;stop=s-a
        regime=reg.get(days[i],'UNAVAILABLE');key=(period,market,regime);anchors[key]['anchors']+=1
        touch=next((j for j in range(i+1,min(i+WATCH+1,len(g))) if g[j,2]<=s),None)
        if touch is None:
            anchors[key]['watch_unknown' if i+WATCH>=len(g) else 'no_touch']+=1;continue
        anchors[key]['touches']+=1
        def rec(method,state,**kw):records.append(dict(period=period,market=market,regime=regime,code=code,anchor=str(days[i]),method=method,state=state,**kw))
        def emit(method,e,entry,intraday=False):
            if e>=len(g):rec(method,'UNKNOWN_ENTRY');return
            if method!='limit' and not stop<entry<t:rec(method,'CANCEL_GAP');return
            # Split exit: half at midpoint between actual entry and frozen target.
            mid=(entry+t)/2 if method=='confirm_split' else None
            q=outcome(g,e,entry,stop,t,mid,intraday)
            if q is None:rec(method,'UNKNOWN_EXIT');return
            ratio,state,first=q;rec(method,state,net=100*(ratio*(1-.0015)/(1+.0015)-1),stress=100*(ratio*(1-.003)/(1+.003)-1),mid_hit=first,gap_entry=bool(method=='limit' and entry<=stop))
        emit('limit',touch,min(s,g[touch,0]),intraday=g[touch,0]>s)
        e=touch+1;emit('next_open',e,g[e,0] if e<len(g) else np.nan)
        conf=None;rsconf=None
        for j in range(touch,min(touch+CONFIRM,len(g))):
            if g[j,3]>=s and g[j,3]>g[j,0] and g[j,3]>g[j-1,3] and rsi[j]>rsi[j-1]:
                if conf is None:conf=j
                if rsconf is None and ret[j]>ir.get(days[j],np.nan) and vr[j]>=1.:rsconf=j
        for method,j in [('confirm',conf),('confirm_rs',rsconf),('confirm_split',conf)]:
            if method=='confirm_rs' and not ir:rec(method,'UNAVAILABLE_CONTEXT');continue
            if j is None:rec(method,'UNKNOWN_CONFIRM' if touch+CONFIRM>len(g) else 'NO_CONFIRM');continue
            e=j+1;emit(method,e,g[e,0] if e<len(g) else np.nan)

def summarize(rows):
    counts=Counter(x['state'] for x in rows);done=[x for x in rows if 'net' in x];n=len(done);unknown=sum(v for k,v in counts.items() if k.startswith('UNKNOWN'))
    return dict(opportunities=len(rows),resolved_trades=n,states=dict(counts),unknown=unknown,win_pct=100*sum(x['net']>0 for x in done)/n if n else None,target_pct=100*counts['TARGET']/n if n else None,stop_pct=100*counts['STOP']/n if n else None,mean_net_pct=float(np.mean([x['net'] for x in done])) if n else None,mean_stress_pct=float(np.mean([x['stress'] for x in done])) if n else None,worst_net_pct=float(min(x['net'] for x in done)) if n else None,unknown_exit_inclusive_lower_bound_pct=(sum(x['net'] for x in done)-100*counts['UNKNOWN_EXIT'])/(n+counts['UNKNOWN_EXIT']) if n+counts['UNKNOWN_EXIT'] else None,gap_entries=sum(x['gap_entry'] for x in done))

def segments(f,days):
    f=f.sort_values(['code','day']).copy();assert not f.duplicated(['code','day']).any() and f.day.isin(days).all();f['seq']=f.day.map(dict(zip(days,range(len(days)))))
    nums=['open','high','low','close','vol','delta','shares','cap']
    for k in nums:f[k]=pd.to_numeric(f[k],errors='coerce')
    valid=np.isfinite(f[nums]).all(axis=1)&f[['open','high','low','close','vol','shares']].gt(0).all(axis=1)&(f.low<=f[['open','close']].min(axis=1))&(f.high>=f[['open','close']].max(axis=1))&(f.cap==f.close*f.shares)
    boundary=(f.code!=f.code.shift())|(f.seq.diff()!=1)|(f.close-f.delta!=f.close.shift())|(f.shares!=f.shares.shift())|~valid|~valid.shift(fill_value=False)
    for _,g in f[valid].groupby(boundary.cumsum()[valid],sort=False):yield g.reset_index(drop=True)

def panel(codes):return set(sorted(set(codes),key=lambda s:(hashlib.sha256(('NOVA_ATR_REVERSAL_FIXED_V1:'+s).encode()).hexdigest(),s))[:100])
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def annual(root):
    frames=defaultdict(list);idx=defaultdict(dict);chosen={};seen=defaultdict(set);digests={}
    for year in range(2016,2024):
        p=root/f'NOVA_KRX_{year}.zip';digests[p.name]=sha(p)
        with zipfile.ZipFile(p) as z:
            m=json.loads(z.read('manifest.json'))
            for item in sorted(m['items'],key=lambda x:(x['day'],x['service'])):
                s=item['service'];day=item['day']
                if s not in (*MARKETS,'KOSPI_INDEX','KOSDAQ_INDEX'):continue
                raw=z.read(item['file']);assert hashlib.sha256(raw).hexdigest()==item['sha256'];q=json.loads(gzip.decompress(raw));rows=q['OutBlock_1'];assert q['day']==day and q['service']==s and len(rows)==item['rows'] and all(x['BAS_DD']==day for x in rows)
                if not rows:continue
                if s in MARKETS:
                    seen[s].add(day)
                    if s not in chosen:chosen[s]=panel(x['ISU_CD'] for x in rows)
                    frames[s].extend(tuple(x[k] for k in COLS) for x in rows if x['ISU_CD'] in chosen[s])
                else:
                    match=[r for r in rows if r['IDX_NM']==('코스피' if s=='KOSPI_INDEX' else '코스닥')];assert len(match)==1
                    px=float(match[0]['CLSPRC_IDX']);assert np.isfinite(px) and px>0;idx[s.split('_')[0]][day]=px
        print('annual read',year,flush=True)
    days=sorted(set(idx['KOSPI'])&set(idx['KOSDAQ']));assert all(set(days)==seen[m]==set(idx[m]) for m in MARKETS)
    return {m:pd.DataFrame(frames[m],columns=NAMES) for m in MARKETS},days,idx,chosen,digests

def recent(root):
    p=root/'NOVA_KRX_20231126_20261125.zip';out={};seen={};chosen={};digests={p.name:sha(p)}
    with zipfile.ZipFile(p) as z:
        for m in MARKETS:
            files=sorted(n for n in z.namelist() if n.startswith(m+'_') and n.endswith('.csv'));parts=[];seen[m]=set()
            for n in files:
                for q in pd.read_csv(z.open(n),usecols=COLS,dtype={'BAS_DD':str,'ISU_CD':str},chunksize=100000):
                    if m not in chosen:chosen[m]=panel(q.loc[q.BAS_DD.eq(q.BAS_DD.min()),'ISU_CD'])
                    seen[m].update(q.BAS_DD.unique());parts.append(q[q.ISU_CD.isin(chosen[m])].rename(columns=dict(zip(COLS,NAMES))))
            out[m]=pd.concat(parts,ignore_index=True);print('recent read',m,flush=True)
    assert seen['KOSPI']==seen['KOSDAQ'];return out,sorted(seen['KOSPI']),{},chosen,digests

def main(root):
    records=[];anchors=defaultdict(Counter);meta={}
    for period,loader in [('2016-2023',annual),('2023-2026',recent)]:
        frames,days,idx,chosen,digests=loader(root);meta[period]=dict(first=days[0],last=days[-1],observed_sessions=len(days),sample_sizes={m:len(chosen[m]) for m in MARKETS},source_sha256=digests)
        for m in MARKETS:
            if idx:
                p=pd.Series(idx[m]).reindex(days);ret=p.pct_change(20,fill_method=None);r=ret.shift(1);reg=dict(zip(days,np.where(r.isna(),'UNAVAILABLE',np.where(r>.03,'UP',np.where(r<-.03,'DOWN','SIDE')))));ir=ret.to_dict()
            else:reg={};ir={}
            for g in segments(frames[m],days):replay(g,reg,ir,period,m,records,anchors)
            print('replayed',period,m,len(records),flush=True)
    groups=defaultdict(list)
    for row in records:
        for key in [(row['period'],row['market'],row['method']),('ALL','ALL',row['method']),('ALL',row['market'],row['method']),(row['period'],row['regime'],row['method'])]:groups[key].append(row)
    return dict(state='EXPLORATORY_ONLY',signal_authorized=False,orders_enabled=False,provider_calls=0,independent_holdout=False,adjusted_prices_verified=False,calendar_independently_verified=False,meta=meta,anchors={'/'.join(k):dict(v) for k,v in anchors.items()},results={'/'.join(k):summarize(v) for k,v in groups.items()})
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.write_text(json.dumps(main(a.root),indent=2,allow_nan=False))
