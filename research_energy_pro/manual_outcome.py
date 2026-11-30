"""Manual, exploratory outcome evaluation only. No schedule, DB writes, orders or activation."""
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
from research_energy_pro.selector import canonical, select, PROTOCOL

HORIZONS=(5,10,20)
FEES=(60,30)
def number(x):
    if isinstance(x,bool):raise ValueError('boolean price')
    try:v=Decimal(str(x))
    except InvalidOperation:raise ValueError('numeric')
    if not v.is_finite():raise ValueError('nonfinite')
    return v
def verify_draft(payload,digest):
    if hashlib.sha256(canonical(payload).encode()).hexdigest()!=digest:raise ValueError('digest')
    if payload.get('kind')!='UNANCHORED_DRAFT_ONLY':raise ValueError('kind')
    s=payload['selection']
    if s!=select(s['day'],payload['feature_rows']) or s['protocol']!=PROTOCOL or s['day']<='20261130':raise ValueError('selection')
    return s
def outcome(day,code,calendar,bars,horizon,fee):
    if horizon not in HORIZONS or fee not in FEES:raise ValueError('configuration')
    if calendar!=sorted(set(calendar)) or any(date.fromisoformat(d).strftime('%Y%m%d')!=d for d in calendar) or day not in calendar:raise ValueError('calendar')
    pos=calendar.index(day)
    if pos+horizon>=len(calendar):return {'state':'PENDING'}
    # Include signal bar to check split / previous-close continuity into next open.
    prev=None;entry=None;low=None;high=None
    try:
        for d in calendar[pos:pos+horizon+1]:
            row=bars.get((d,code))
            if row is None:raise ValueError('missing bar')
            o,h,l,c,delta,shares,vol=map(number,(row[k] for k in ('open','high','low','close','delta','shares','volume')))
            if not (0<l<=min(o,c)<=max(o,c)<=h and shares>0 and vol>0):raise ValueError('OHLCV')
            if prev is not None and (c-delta!=prev[0] or shares!=prev[1]):raise ValueError('continuity')
            prev=(c,shares)
            if d!=day:
                if entry is None:entry=o
                low=l if low is None else min(low,l)
                high=h if high is None else max(high,h)
        f=Decimal(fee)/10000
        net=100*(c/entry*(1-f)/(1+f)-1)
        mae=100*(low/entry-1);mfe=100*(high/entry-1)
        return {'state':'KNOWN','net_pct':float(net),'mae_pct':float(mae),'mfe_pct':float(mfe),'clean':net>=3 and mae>-5,'adverse':net<=-5 or mae<=-5}
    except (KeyError,ValueError,InvalidOperation,TypeError):
        return {'state':'UNKNOWN'}
def evaluate(payload,digest,calendar,bars):
    s=verify_draft(payload,digest)
    return {'day':s['day'],'status':'EXPLORATORY_UNANCHORED_ONLY','calendar_verified':False,'inventory_verified':False,'prospective_receipt':False,'orders_enabled':False,
            'strategies':{k:[{'code':c,'horizon':h,'fee_bps_per_side':f,**outcome(s['day'],c,calendar,bars,h,f)} for c in s[k] for h in HORIZONS for f in FEES] for k in ('atr','energy','pro','exploratory_pair')}}
def self_test():
    from research_energy_pro.selector import draft_receipt
    from datetime import timedelta
    calendar=[(date(2026,12,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(21)]
    day=calendar[0];code='000001'
    r=dict(day=day,code=code,core=True,turnover_log=10.,atr_pct=.03,compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.2)
    d=draft_receipt(day,[r],'a'*64)
    bars={(t,code):dict(open=100,high=110,low=99,close=105,delta=5 if i==0 else 0,shares=1000,volume=100) for i,t in enumerate(calendar)}
    x=evaluate(d['payload'],d['sha256'],calendar,bars)
    assert len(x['strategies']['pro'])==6 and all(y['clean'] for y in x['strategies']['pro'])
    assert not x['prospective_receipt']
    assert outcome(day,code,calendar[:5],bars,5,60)['state']=='PENDING'
    b=dict(bars);b.pop((calendar[3],code))
    assert outcome(day,code,calendar,b,5,60)['state']=='UNKNOWN'
    b=dict(bars);b[(calendar[1],code)]=dict(b[(calendar[1],code)],shares=2000)
    assert outcome(day,code,calendar,b,5,60)['state']=='UNKNOWN'
    b=dict(bars);b[(calendar[2],code)]=dict(b[(calendar[2],code)],low=95)
    assert outcome(day,code,calendar,b,5,60)['adverse']
    try:evaluate(d['payload'],'0'*64,calendar,bars)
    except ValueError:pass
    else:raise AssertionError('invalid digest accepted')
    print('OUTCOME_SYNTHETIC_TESTS_OK; no external evidence')
if __name__=='__main__':self_test()
