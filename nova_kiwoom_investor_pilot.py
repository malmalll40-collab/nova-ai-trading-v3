"""Bounded Kiwoom native investor history and aligned strength research.
ka10059 is documented as per-stock investor history. Requested native share
unit is one share (unit_tp=1), but actual unit/venue/publication is unverified.
No automatic collection, storage, recommendation or order integration.
"""
from datetime import date
from decimal import Decimal
import re
from krx_publication import local
from nova_kiwoom_strength_pilot import PANEL,WINDOW,plan as strength_plan
from nova_kiwoom_program_pilot import post,INVESTOR_PATH,INVESTOR_API_ID

FIELDS={'foreign':'frgnr_invsr','institution':'orgn','individual':'ind_invsr'}

def plan(symbol,now):
    body,days=strength_plan(symbol,now)
    return dict(body,dt=days[-1].strftime('%Y%m%d'),amt_qty_tp='2',trde_tp='0',unit_tp='1'),days

def native_investor(payload,days,today):
    if type(today) is not date or len(days)!=WINDOW or list(days)!=sorted(set(days)) or any(type(d) is not date or d>=today for d in days):
        raise ValueError('SESSION_WINDOW')
    if not isinstance(payload,dict) or type(payload.get('return_code')) is not int or payload['return_code']!=0:
        raise ValueError('RESPONSE')
    rows=payload.get('stk_invsr_orgn')
    if not isinstance(rows,list) or not 0<len(rows)<=1000:raise ValueError('ROWS')
    wanted={d.strftime('%Y%m%d') for d in days};seen=set();values={}
    for row in rows:
        if not isinstance(row,dict):raise ValueError('ROW')
        day=row.get('dt')
        if not isinstance(day,str) or not re.fullmatch(r'\d{8}',day):raise ValueError('DATE')
        stamp=date.fromisoformat(day)
        if stamp>days[-1] or day in seen:raise ValueError('FUTURE_OR_DUPLICATE')
        seen.add(day)
        if day not in wanted:
            if min(wanted)<=day<=max(wanted):raise ValueError('NONSESSION')
            continue
        rec={}
        for key,field in FIELDS.items():
            v=row.get(field)
            if type(v) not in (str,int) or not re.fullmatch(r'[+-]?\d{1,18}',str(v)):raise ValueError('NATIVE_NET_MISSING')
            rec[key]=int(v)
        values[day]=rec
    if set(values)!=wanted:raise ValueError('MISSING_SESSION')
    series=[dict(day=date.fromisoformat(d).isoformat(),**values[d]) for d in sorted(values)]
    return dict(state='NATIVE_INVESTOR_RESEARCH_ONLY',asof=days[-1].isoformat(),sessions=WINDOW,
                series=series,net5_native={k:sum(r[k] for r in series) for k in FIELDS},
                positive_days={k:sum(r[k]>0 for r in series) for k in FIELDS},
                joint_positive_days=sum(r['foreign']>0 and r['institution']>0 for r in series),
                provider='KIWOOM',api_id=INVESTOR_API_ID,requested_unit='shares_1',
                today_excluded=True,scope_verified=False,unit_verified=False,
                historical_availability_verified=False,research_only=True,
                signal_authorized=False,orders_enabled=False)

def capture(session,token,*,symbol,now):
    body,days=plan(symbol,now)
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,1000}',token):raise ValueError('TOKEN')
    _,payload=post(session,INVESTOR_PATH,body,{'authorization':'Bearer '+token,'api-id':INVESTOR_API_ID,'cont-yn':'N','next-key':''})
    return dict(native_investor(payload,days,local(now).date()),symbol=symbol,quote_calls=1)

def align_native(strength,investor):
    """Date-aligned descriptive observations, no calibrated score or signal."""
    if (strength.get('state')!='NATIVE_STRENGTH_RESEARCH_ONLY' or investor.get('state')!='NATIVE_INVESTOR_RESEARCH_ONLY'
        or strength.get('symbol') not in PANEL or strength.get('symbol')!=investor.get('symbol')
        or strength.get('asof')!=investor.get('asof')):raise ValueError('ALIGNMENT')
    a,b=strength.get('series'),investor.get('series')
    if not isinstance(a,list) or not isinstance(b,list) or len(a)!=WINDOW or len(b)!=WINDOW:raise ValueError('ALIGNMENT')
    days=[r['day'] for r in a]
    if days!=[r['day'] for r in b] or days!=sorted(set(days)) or days[-1]!=strength['asof']:raise ValueError('ALIGNMENT')
    for d in days:
        if date.fromisoformat(d).isoformat()!=d:raise ValueError('ALIGNMENT')
    v=[Decimal(r['native_strength']) for r in a]
    if any(not x.is_finite() or x<=0 for x in v) or any(type(r[k]) is not int for r in b for k in FIELDS):raise ValueError('NATIVE_VALUES')
    return dict(state='ALIGNED_NATIVE_RESEARCH_ONLY',symbol=strength['symbol'],asof=days[-1],sessions=WINDOW,
                strength_change_native_points=str(v[-1]-v[0]),
                joint_positive_days=sum(r['foreign']>0 and r['institution']>0 for r in b),
                rising_strength_joint_positive_days=sum(v[i]>v[i-1] and b[i]['foreign']>0 and b[i]['institution']>0 for i in range(1,WINDOW)),
                scope_verified=False,unit_verified=False,historical_availability_verified=False,
                research_only=True,signal_authorized=False,orders_enabled=False)
