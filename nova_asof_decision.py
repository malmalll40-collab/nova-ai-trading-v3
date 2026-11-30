"""Retrospective, read-only 13-role/5-Core diagnostics using only selected-day or earlier observations."""
import csv,hashlib,io,math
from datetime import date,timedelta
from nova_chart_archive import request_args,DateUnavailable,ArchiveBusy,LOCK
from research_krx_archive import tx,load,chunk,NS,MANIFEST_SHA
SEED_SHA='65f04eed245d764cde4cbf8ac42e1a6b775ee6895dffdc80f873b459f0b1af81'
HISTORY_LIMIT=250
def index_seed(raw):
    import pandas as pd
    if len(raw)!=33511 or hashlib.sha256(raw).hexdigest()!=SEED_SHA:raise ValueError('index hash')
    df=pd.read_csv(io.BytesIO(raw),dtype={'day':str})
    if list(df.columns)!=['day','market','close'] or len(df)!=1458 or df.duplicated(['day','market']).any() or not df.groupby('day').market.nunique().eq(2).all() or set(df.market)!={'KOSPI','KOSDAQ'} or not all(math.isfinite(v) and v>0 for v in df.close):raise ValueError('index seed')
    return df

def segment(days,bars,selected):
    """Latest uninterrupted valid price/share segment; never bridge a missing session."""
    if selected not in days:raise DateUnavailable('selected date missing')
    out=[]
    for d in reversed([x for x in days if x<=selected]):
        r=bars.get(d)
        if r is None:break
        o,h,l,c,v,delta,shares,cap=r
        if not (0<l<=min(o,c)<=max(o,c)<=h and v>0 and shares>0 and cap==c*shares):break
        if out:
            nxt=out[-1][1]
            if nxt[3]-nxt[5]!=c or nxt[6]!=shares:break
        out.append((d,r))
        if len(out)==HISTORY_LIMIT:break
    return out[::-1]

def evaluate(symbol,selected,days,bars,benchmark):
    import pandas as pd
    from engine import Config,WARMUP,feature_frame,decide
    from core_comparison import _core_at
    from nova_energy_research import energy_setup
    from research_energy_pro.selector import THRESHOLDS
    asked,market,_=request_args(symbol,selected,60,True)
    dd=asked.strftime('%Y%m%d')
    history=segment(days,bars,dd)
    meta=dict(symbol=symbol,selected_day=selected,research_only=True,retrospective=True,orders_enabled=False,
              modifies_live_signal=False,calendar_verified=False,adjusted_prices_verified=False,publication_time_verified=False,
              market_rank_verified=False,live_final_signal_verified=False,history_bars=len(history),history_limit=HISTORY_LIMIT,
              history_start=date.fromisoformat(history[0][0]).isoformat() if history else None)
    if len(history)<WARMUP:return dict(**meta,status='INSUFFICIENT',reason='연속 유효 일봉 65개 미만')
    data=pd.DataFrame([r[:5] for _,r in history],columns=['Open','High','Low','Close','Volume'],index=pd.to_datetime([d for d,_ in history],format='%Y%m%d'))
    f=feature_frame(data,'스윙')
    if len(f)!=len(history) or f.index[-1].strftime('%Y%m%d')!=dd:raise ValueError('engine history mismatch')
    d=decide(f,Config.for_mode('스윙'))
    refs={date.fromisoformat(k).isoformat():float(v) for k,v in benchmark.items() if k<dd}
    core=_core_at(f,len(f)-1,refs)
    c,h,l,v=(f[k].astype(float) for k in ('Close','High','Low','Volume'))
    tr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1)
    compression=float(tr.tail(5).mean()/tr.tail(20).mean()) if tr.tail(20).mean()>0 else None
    setup=None;pro=None
    if len(history)>=145 and core['status']=='READY' and compression is not None:
        setup=energy_setup(core['signal'],d.atr/d.reference,compression,float(c.iloc[-1]/c.iloc[-6]-1))
        width=(h.rolling(10).max()-l.rolling(10).min())/l.rolling(10).min()
        prior=float(width.iloc[-11])
        mult=((2*c-h-l)/(h-l).replace(0,float('nan'))).fillna(0)
        cmf=float((mult*v).tail(20).sum()/v.tail(20).sum())
        ret20=float(c.iloc[-1]/c.iloc[-21]-1)
        rr=float(width.iloc[-1]/prior) if prior>0 else None
        if rr is not None and all(math.isfinite(x) for x in (rr,cmf,ret20)):
            tests=[rr<THRESHOLDS[0],cmf>THRESHOLDS[1],ret20>THRESHOLDS[2]]
            pro=dict(local_condition=bool(setup and setup['qualified'] and sum(tests)>=2),passed=sum(tests),
                     range_ratio=rr,cmf=cmf,ret20=ret20,market_rank_verified=False,official_selection=False)
    def num(x):return float(x) if x is not None and math.isfinite(x) else None
    return dict(**meta,status='READY',baseline=dict(signal=d.signal,buy=d.buy_votes,sell=d.sell_votes,hold=d.hold_votes,
                  risk_veto=d.risk_veto,reference=num(d.reference),atr=num(d.atr),stop=num(d.stop),target=num(d.target),
                  votes=[dict(role=v.role,direction=v.label,reason=v.reason) for v in d.votes]),
                five_core=core,energy_local=setup,pro_local=pro,
                caveat='현재 고정 규칙의 과거 재계산. 최대 250개 연속 원본 봉; 당시 실제 추천·전체시장 순위·재무/뉴스·최종 운영 신호 아님.')

def read_decision(dsn,symbol,selected):
    d,market,code=request_args(symbol,selected,60,True)
    dd=d.strftime('%Y%m%d');lo=(d-timedelta(days=420)).strftime('%Y%m%d')
    if not LOCK.acquire(blocking=False):raise ArchiveBusy('archive busy')
    try:
        with tx(dsn) as cur:
            m,_=load(cur)
            cur.execute(f"SELECT body FROM {NS}.index_seed WHERE id='index_20261125'")
            seed=cur.fetchone()
            if seed is None:raise ValueError('index unavailable')
            idx=index_seed(bytes(seed[0]))
            # Index calendar is observed, not independently authenticated.
            ix=idx[(idx.market==market)&(idx.day>=lo)&(idx.day<=dd)]
            days=sorted(ix.day.tolist())
            if dd not in days:raise DateUnavailable('exact date required')
            xs=[x for x in m['chunks'] if x['market']==market and x['last_day']>=lo and x['first_day']<=dd]
            if not xs or len(xs)>16:raise DateUnavailable('history bound')
            bars={};seen=set();observed=set()
            for x in xs:
                cur.execute(f'SELECT body,rows,raw_sha FROM {NS}.chunk WHERE id=%s AND name=%s',(MANIFEST_SHA,x['file']))
                row=cur.fetchone()
                if not row or row[1:]!=(x['rows'],x['raw_sha256']):raise ValueError('chunk metadata')
                for r in csv.DictReader(io.StringIO(chunk(bytes(row[0]),x).decode('utf-8-sig'))):
                    t=r['BAS_DD']
                    if not lo<=t<=dd:continue
                    observed.add(t)
                    if r['ISU_CD']!=code:continue
                    if t in seen:raise ValueError('duplicate')
                    seen.add(t)
                    try:bars[t]=tuple(int(r[k].replace(',','')) for k in ('TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','TDD_CLSPRC','ACC_TRDVOL','CMPPREVDD_PRC','LIST_SHRS','MKTCAP'))
                    except (TypeError,ValueError):continue
            if observed!=set(days):raise ValueError('market/index observed date mismatch')
            return evaluate(symbol,selected,days,bars,dict(zip(ix.day,ix.close)))
    finally:LOCK.release()
