"""Read-only daily Kiwoom execution-strength research, no runtime activation.
ka10047 schema: /api/dostk/mrkcond, stk_cd, cntr_str_daly.
Provider's *_5min/_20min/_60min fields have ambiguous daily labels; do not
consume them. Compute own trailing means from completed native daily rows.
No verified exchange scope, historical availability or signal authorization.
"""
from datetime import date,timedelta
from decimal import Decimal
import re
from krx_publication import local,latest_published
from krx_calendar_verified import get_krx_session_dates
from nova_kiwoom_program_pilot import PROGRAM_PATH,post
API_ID='ka10047'
PANEL=('005930.KS','000660.KS','247540.KQ')
WINDOW=5

def plan(symbol,now):
    now=local(now)
    if symbol not in PANEL:raise ValueError('PILOT_SYMBOL')
    cal=get_krx_session_dates(now.date()-timedelta(days=40),now.date())
    target=latest_published(now,cal)
    days=[d for d in cal if target is not None and d<=target][-WINDOW:]
    if len(days)!=WINDOW:raise ValueError('PUBLICATION_OR_CALENDAR')
    return {'stk_cd':symbol[:6]},days

def native_strength(payload,days,today):
    if type(today) is not date or len(days)!=WINDOW or list(days)!=sorted(set(days)) or any(type(d) is not date or d>=today for d in days):
        raise ValueError('SESSION_WINDOW')
    if not isinstance(payload,dict) or type(payload.get('return_code')) is not int or payload['return_code']!=0:
        raise ValueError('RESPONSE')
    rows=payload.get('cntr_str_daly')
    if not isinstance(rows,list) or not 0<len(rows)<=1000:raise ValueError('ROWS')
    wanted={d.strftime('%Y%m%d') for d in days};seen=set();values={}
    for row in rows:
        if not isinstance(row,dict):raise ValueError('ROW')
        d=row.get('dt')
        if not isinstance(d,str) or not re.fullmatch(r'\d{8}',d):raise ValueError('DATE')
        stamp=date.fromisoformat(d)
        if stamp>today or d in seen:raise ValueError('FUTURE_OR_DUPLICATE')
        seen.add(d)
        if d not in wanted:
            if min(wanted)<=d<=max(wanted):raise ValueError('NONSESSION')
            continue
        raw=row.get('cntr_str')
        if type(raw) not in (str,int) or not re.fullmatch(r'\+?\d{1,9}(?:\.\d{1,6})?',str(raw)):
            raise ValueError('STRENGTH')
        v=Decimal(str(raw))
        # Zero native strength may be undefined/no executions; don't impute.
        if v<=0:raise ValueError('ZERO_OR_UNKNOWN_STRENGTH')
        values[d]=v
    if set(values)!=wanted:raise ValueError('MISSING_SESSION')
    ordered=sorted(values)
    v=[values[d] for d in ordered]
    return dict(state='NATIVE_STRENGTH_RESEARCH_ONLY',asof=days[-1].isoformat(),
                sessions=WINDOW,latest_native_strength=str(v[-1]),
                mean5_native_strength=str(sum(v)/WINDOW),
                change5_native_points=str(v[-1]-v[0]),
                series=[dict(day=date.fromisoformat(d).isoformat(),native_strength=str(values[d])) for d in ordered],
                provider='KIWOOM',api_id=API_ID,today_excluded=True,
                scope_verified=False,historical_availability_verified=False,
                unit_verified=False,research_only=True,signal_authorized=False,orders_enabled=False)

def capture(session,token,*,symbol,now):
    body,days=plan(symbol,now)
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,1000}',token):raise ValueError('TOKEN')
    _,payload=post(session,PROGRAM_PATH,body,{'authorization':'Bearer '+token,'api-id':API_ID,'cont-yn':'N','next-key':''})
    return dict(native_strength(payload,days,local(now).date()),symbol=symbol,quote_calls=1)
