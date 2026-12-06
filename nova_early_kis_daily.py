"""Pure early-data pilot protocol. No HTTP, DB, scheduler, live signals or order functions."""
from datetime import datetime,date,time,timedelta
from zoneinfo import ZoneInfo
import json,re,hashlib
KST=ZoneInfo('Asia/Seoul')
PATH='/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice'
TR='FHKST03010100'
# Small fixed panel, deliberately not a representative market sample.
PANEL=('005930','000660','247540','086520')
WINDOWS=(time(16),time(20,30))
FIELDS={'open':('stck_oprc','TDD_OPNPRC'),'high':('stck_hgpr','TDD_HGPRC'),'low':('stck_lwpr','TDD_LWPRC'),'close':('stck_clpr','TDD_CLSPRC'),'volume':('acml_vol','ACC_TRDVOL'),'turnover':('acml_tr_pbmn','ACC_TRDVAL')}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def aware(now):
    require(isinstance(now,datetime) and now.utcoffset() is not None,'time')
    return now.astimezone(KST)
def day_ok(d):
    return isinstance(d,str) and re.fullmatch('[0-9]{8}',d) and date.fromisoformat(d).strftime('%Y%m%d')==d
def plan(now,session,close,calendar_verified):
    """Only plans one bounded sample in a 20-minute window after actual close.
    Calendar status is supplied by caller, not verified here. Never dispatches.
    """
    now=aware(now)
    require(calendar_verified is True and type(session) is date and session==now.date() and session.weekday()<5 and type(close) is time,'session')
    ended=datetime.combine(session,close,KST)+timedelta(minutes=30)
    windows=[datetime.combine(session,t,KST) for t in WINDOWS]
    allowed=[w for w in windows if w>=ended and w<=now<w+timedelta(minutes=20)]
    d=session.strftime('%Y%m%d')
    if not allowed:return dict(state='OUTSIDE_PILOT_WINDOW',requests=[],dispatch_enabled=False,activation_authorized=False,orders_enabled=False)
    return dict(state='PROPOSED_ONLY',slot=allowed[0].isoformat(),requests=[dict(code=c,path=PATH,tr_id=TR,params={'FID_COND_MRKT_DIV_CODE':'J','FID_INPUT_ISCD':c,'FID_INPUT_DATE_1':d,'FID_INPUT_DATE_2':d,'FID_PERIOD_DIV_CODE':'D','FID_ORG_ADJ_PRC':'1'}) for c in PANEL],dispatch_enabled=False,activation_authorized=False,orders_enabled=False)
def integer(x):
    require(type(x) in (int,str),'number type')
    s=str(x)
    require(re.fullmatch(r'[0-9]+',s) is not None,'integer')
    v=int(s);require(v<2**63,'range');return v
def values(r,source):
    x={k:integer(r[names[source]]) for k,names in FIELDS.items()}
    o,h,l,c,v,t=(x[k] for k in FIELDS)
    require(0<l<=min(o,c)<=max(o,c)<=h and v>0 and t>0,'invalid bar')
    return x
def observation(payload,day,code,observed_at,slot):
    """Caller-provided response and observation time are not independent proof."""
    require(day_ok(day) and code in PANEL,'identity')
    at=aware(observed_at);start=aware(slot)
    require(at.date()==start.date()==date.fromisoformat(day) and start.time() in WINDOWS and start<=at<start+timedelta(minutes=20),'capture window')
    require(isinstance(payload,dict) and payload.get('rt_cd')=='0','provider status')
    rows=payload.get('output2');require(isinstance(rows,list) and len(rows)==1 and rows[0].get('stck_bsop_date')==day,'exact day')
    x=values(rows[0],0)
    raw=json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
    return dict(day=day,code=code,observed_at=at.isoformat(),slot=start.isoformat(),values=x,response_sha256=hashlib.sha256(raw).hexdigest(),basis='KIS_J_FHKST03010100_RAW_1_CALLER_ASSERTED',provider_identity_verified=False,external_timestamp_verified=False,complete_market=False,activation_authorized=False,orders_enabled=False)
def compare(obs,krx):
    require(krx['BAS_DD']==obs['day'] and krx['ISU_CD']==obs['code'],'KRX identity')
    x=values(krx,1);a=obs['values'];require(set(a)==set(x),'fields')
    exact={k:a[k]==x[k] for k in x}
    return dict(day=obs['day'],code=obs['code'],slot=obs['slot'],exact=exact,ohlc_equal=all(exact[k] for k in ('open','high','low','close')),all_six_equal=all(exact.values()),volume_delta_pct=100*(a['volume']-x['volume'])/x['volume'],turnover_delta_pct=100*(a['turnover']-x['turnover'])/x['turnover'],shares_verified=False,market_cap_verified=False,inventory_verified=False,etf_verified=False,live_feature_parity_verified=False,activation_authorized=False,orders_enabled=False)
def self_test():
    d=date(2026,12,7);s=datetime.combine(d,time(16),KST)
    p=plan(s,d,time(15,30),True)
    assert len(p['requests'])==4 and all(q['params']['FID_ORG_ADJ_PRC']=='1' for q in p['requests']) and not p['dispatch_enabled']
    assert not plan(s-timedelta(minutes=1),d,time(15,30),True)['requests']
    assert not plan(s,d,time(16),True)['requests']
    assert not plan(s+timedelta(minutes=20),d,time(15,30),True)['requests']
    assert len(plan(datetime.combine(d,time(20,30),KST),d,time(15,30),True)['requests'])==4
    a={'rt_cd':'0','output2':[dict(stck_bsop_date='20261207',stck_oprc='100',stck_hgpr='110',stck_lwpr='90',stck_clpr='105',acml_vol='1000',acml_tr_pbmn='100000')]}
    o=observation(a,'20261207',PANEL[0],s,s)
    k=dict(BAS_DD='20261207',ISU_CD=PANEL[0],TDD_OPNPRC='100',TDD_HGPRC='110',TDD_LWPRC='90',TDD_CLSPRC='105',ACC_TRDVOL='1000',ACC_TRDVAL='100000')
    assert compare(o,k)['all_six_equal']
    q=compare(o,dict(k,ACC_TRDVOL='1100'));assert q['ohlc_equal'] and not q['all_six_equal'] and q['volume_delta_pct']<0 and not q['activation_authorized']
    bad=[lambda:plan(s,d,time(15,30),False),lambda:observation(dict(a,output2=a['output2']*2),'20261207',PANEL[0],s,s),lambda:observation(a,'20261206',PANEL[0],s,s),lambda:observation(a,'20261207',PANEL[0],s-timedelta(seconds=1),s),lambda:observation(dict(a,rt_cd='1'),'20261207',PANEL[0],s,s),lambda:compare(o,dict(k,ACC_TRDVAL='0')),lambda:compare(o,dict(k,ISU_CD='000660')),lambda:compare(o,dict(k,TDD_LWPRC='120'))]
    for fn in bad:
        try:fn()
        except ValueError:continue
        raise AssertionError('invalid evidence accepted')
    print('EARLY_KIS_PILOT_PROTOCOL_OK')
if __name__=='__main__':self_test()
