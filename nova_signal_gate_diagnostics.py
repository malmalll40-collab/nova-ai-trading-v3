"""Read-only explanation of the existing frozen prior-session market gate.
Daily archive summary is metadata, not independent raw-payload verification.
Never changes selection or certifies missing data as zero.
"""
import csv,io,hashlib,math,statistics
from nova_chart_replay import INDEX_SHA

MARKETS=('KOSPI','KOSDAQ')

def gate(values):
    if len(values)<51 or any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in values):
        raise ValueError('INDEX_HISTORY')
    v=values[-51:];close=v[-1]
    ma20=statistics.mean(v[-20:]);ma50=statistics.mean(v[-50:])
    ret20=close/v[-21]-1
    vol20=statistics.pstdev([b/a-1 for a,b in zip(v[-21:-1],v[-20:])])
    reasons=[]
    if close<=ma20:reasons.append('INDEX_BELOW_MA20')
    if ma20<=ma50:reasons.append('MA20_BELOW_MA50')
    if ret20<0:reasons.append('NEGATIVE_RET20')
    if vol20>.04:reasons.append('HIGH_VOL20')
    return dict(passed=not reasons,reasons=reasons,close=close,ma20=round(ma20,4),ma50=round(ma50,4),
                ret20_pct=round(100*ret20,4),vol20_pct=round(100*vol20,4))

def diagnose(days,targets,values):
    if days!=sorted(set(days)) or len(targets)>30 or len(targets)!=len(set(targets)) or not set(targets)<=set(days):
        raise ValueError('SCOPE')
    out=[]
    for d in sorted(targets):
        i=days.index(d)
        if i<51:continue
        prior=days[i-51:i]
        markets={}
        for m in MARKETS:
            try:markets[m]=gate([values[(x,m)] for x in prior])
            except (KeyError,ValueError,TypeError):continue
        if markets:out.append(dict(day=d,prior_day=prior[-1],markets=markets))
    return dict(state='STORED_INDEX_METADATA_DIAGNOSTIC',days=out,
                raw_daily_payload_reverified=False,research_only=True,orders_enabled=False)

def read(cur,days,targets):
    cur.execute("SELECT body FROM public.nova_chart_index_seed_20261125 WHERE id='index_20261125'")
    row=cur.fetchone()
    if row is None:raise ValueError('SEED')
    raw=bytes(row[0])
    if hashlib.sha256(raw).hexdigest()!=INDEX_SHA:raise ValueError('SEED_HASH')
    values={}
    for r in csv.DictReader(io.StringIO(raw.decode('ascii'))):
        k=(r['day'],r['market'])
        if k in values or r['market'] not in MARKETS:raise ValueError('SEED_ROW')
        values[k]=float(r['close'])
    wanted=sorted({x for d in targets for x in days[max(0,days.index(d)-51):days.index(d)] if x>'20261125'})
    if len(wanted)>90:raise ValueError('SCOPE')
    if wanted:
        cur.execute("SELECT day,summary FROM nova_krx_daily_v1.daily WHERE day=ANY(%s)",(wanted,))
        for day,summary in cur.fetchall():
            if day not in wanted or not isinstance(summary,dict) or summary.get('day')!=day or summary.get('complete') is not True:continue
            idx=summary.get('index_close')
            if not isinstance(idx,dict) or set(idx)!=set(MARKETS):continue
            for m in MARKETS:values[(day,m)]=idx[m]
    return diagnose(days,targets,values)
