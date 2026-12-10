"""Offline, bounded Kiwoom market microstructure diagnostics.

Schema references: official Kiwoom REST examples for ka10025, ka10004 and
https://openapi.kiwoom.com/guide/apiGuideContents/14/0B.
No socket, API call, collection, storage, trade or signal integration.
All outputs are observations; displayed depth is cancellable, not executed flow.
"""
from datetime import date,datetime,time
from decimal import Decimal
import re
from krx_publication import local,KST
from nova_kiwoom_sector_risk_research import integer,decimal,rows,META

PANEL=('005930.KS','000660.KS','247540.KQ')

def symbol_code(symbol):
    if symbol not in PANEL:raise ValueError('PILOT_SYMBOL')
    return symbol[:6]

def native_price(v):
    # The official real-time examples include signed price display values.
    # Use positive magnitude for geometry, never interpret its sign as trade side.
    n=abs(integer(v,signed=True))
    if n<=0:raise ValueError('PRICE')
    return n

def pct(v):
    return str(v.quantize(Decimal('.0001')))

def profile_snapshot(payload,*,symbol,observed_at,cycle_days,requested_market):
    code=symbol_code(symbol);observed=local(observed_at)
    if cycle_days not in (50,100,150,200,250,300) or requested_market!=('KOSPI' if symbol.endswith('.KS') else 'KOSDAQ'):
        raise ValueError('PROFILE_SCOPE')
    data=rows(payload,'prps_cnctr')
    matched=[];seen=set()
    for r in data:
        if not isinstance(r.get('stk_cd'),str) or not re.fullmatch(r'\d{6}',r['stk_cd']):raise ValueError('SYMBOL')
        if r['stk_cd']!=code:continue
        lo=native_price(r.get('pric_strt'));hi=native_price(r.get('pric_end'))
        current=native_price(r.get('cur_prc'));qty=integer(r.get('prps_qty'))
        ratio=decimal(r.get('prps_rt'))
        if lo>hi or qty<=0 or not 0<=ratio<=100 or (lo,hi) in seen:raise ValueError('PROFILE_ROW')
        seen.add((lo,hi))
        matched.append(dict(low=lo,high=hi,current_price=current,volume_native=qty,
                            ratio_native_pct=str(ratio),
                            position='ABOVE' if lo>current else 'BELOW' if hi<current else 'INSIDE'))
    if not matched: return dict(META,state='SYMBOL_NOT_IN_RETURNED_SELECTION',symbol=symbol,rows=[],coverage_verified=False)
    if len({r['current_price'] for r in matched})!=1:raise ValueError('INCONSISTENT_PRICE')
    matched.sort(key=lambda r:(r['low'],r['high']))
    # The endpoint is a screened selection, not a complete volume-at-price histogram.
    return dict(META,state='PROFILE_SELECTION_RESEARCH_ONLY',api_id='ka10025',symbol=symbol,
                observed_at=observed.isoformat(),requested_market=requested_market,cycle_days=cycle_days,
                rows=matched,coverage_verified=False,response_asof_verified=False,
                complete_histogram=False,overlap_possible=True,support_resistance_confirmed=False)

def stamp(raw):
    if not isinstance(raw,str) or not re.fullmatch(r'\d{6}',raw):raise ValueError('TIME')
    return time(int(raw[:2]),int(raw[2:4]),int(raw[4:]))

def regular_stamp(raw,observed,session_day,*,max_age=15):
    observed=local(observed)
    if type(session_day) is not date or observed.date()!=session_day:raise ValueError('SESSION_DAY')
    t=stamp(raw)
    if not time(9)<=t<=time(15,30):raise ValueError('REGULAR_TIME')
    age=(observed-datetime.combine(session_day,t,tzinfo=KST)).total_seconds()
    if not 0<=age<=max_age:raise ValueError('STALE_OR_FUTURE')
    return t,age

def depth_snapshot(payload,*,symbol,observed_at,session_day):
    symbol_code(symbol)
    if not isinstance(payload,dict) or type(payload.get('return_code')) is not int or payload['return_code']!=0:raise ValueError('RESPONSE')
    t,age=regular_stamp(payload.get('bid_req_base_tm'),observed_at,session_day)
    sides={}
    for side in ('buy','sel'):
        levels=[]
        for n in range(1,11):
            prefix=side+'_fpr_' if n==1 else side+'_'+str(n)+'th_pre_'
            p=native_price(payload.get(prefix+'bid'))
            q=integer(payload.get(prefix+'req'))
            levels.append(dict(price=p,quantity_native=q))
        prices=[r['price'] for r in levels]
        if prices!=sorted(set(prices),reverse=side=='buy'):raise ValueError('DEPTH_ORDER')
        sides[side]=levels
    bid,ask=sides['buy'][0]['price'],sides['sel'][0]['price']
    if bid>=ask:raise ValueError('CROSSED_OR_LOCKED_BOOK')
    b=sum(x['quantity_native'] for x in sides['buy']);a=sum(x['quantity_native'] for x in sides['sel'])
    if b+a<=0:raise ValueError('EMPTY_BOOK')
    return dict(META,state='DEPTH_SNAPSHOT_RESEARCH_ONLY',api_id='ka10004',symbol=symbol,
                observed_at=local(observed_at).isoformat(),reference_time=t.isoformat(),age_seconds=age,
                bids=sides['buy'],asks=sides['sel'],spread_native=ask-bid,
                spread_bps=pct(Decimal(ask-bid)*20000/(ask+bid)),
                depth_imbalance=pct(Decimal(b-a)/(b+a)),bid_total10_native=b,ask_total10_native=a,
                response_symbol_verified=False,session_calendar_verified=False,
                exchange_verified=False,execution_inferred=False)

TRADE_FIDS=('10','13','15','1314','1315','1316','228')
def trade_field_format(value):
    """Bounded categories only; never return provider text."""
    if value is None:return 'MISSING'
    if type(value) is int:return 'INTEGER_TYPE'
    if not isinstance(value,str):return 'OTHER_TYPE'
    if not value:return 'EMPTY'
    if not value.strip():return 'WHITESPACE_ONLY'
    if len(value)>64:return 'TOO_LONG'
    if value!=value.strip():return 'PADDED'
    if re.fullmatch(r'[+][0-9]+',value):return 'PLUS_INTEGER'
    if re.fullmatch(r'[-][0-9]+',value):return 'MINUS_INTEGER'
    if re.fullmatch(r'[0-9]+',value):return 'UNSIGNED_INTEGER'
    if re.fullmatch(r'[+-]?[0-9]+\.[0-9]+',value):return 'DECIMAL'
    return 'OTHER_TEXT'

def trade_field_formats(event):
    v=event.get('values') if isinstance(event,dict) else None
    if not isinstance(v,dict):return {}
    return {k:trade_field_format(v.get(k)) for k in TRADE_FIDS}

def trade_int(v,fid,signed=False):
    try:return integer(v,signed=signed)
    except ValueError:raise ValueError('NATIVE_INTEGER_FID_'+fid) from None

def trade_event(event,*,symbol,observed_at,session_day):
    code=symbol_code(symbol)
    if not isinstance(event,dict) or event.get('type')!='0B' or event.get('item')!=code or not isinstance(event.get('values'),dict):raise ValueError('EVENT')
    v=event['values']
    if v.get('9081')!='KRX' or v.get('290')!='2':raise ValueError('VENUE_OR_PHASE')
    t,age=regular_stamp(v.get('20'),observed_at,session_day,max_age=5)
    price=abs(trade_int(v.get('10'),'10',signed=True))
    if price<=0:raise ValueError('PRICE')
    cum=trade_int(v.get('13'),'13')
    if cum<=0:raise ValueError('CUMULATIVE_VOLUME')
    # FID15 is independently documented as signed executed quantity.
    # Do not guess optional FID sign conventions or silently accept contradictions.
    explicit=[v.get(k) for k in ('1316','1315','1314')]
    missing=[x is None or x=='' for x in explicit]
    raw=v.get('15')
    def signed_quantity():
        if not isinstance(raw,str) or not re.fullmatch(r'[+-][0-9]{1,18}',raw):raise ValueError('SIGNED_VOLUME')
        q=trade_int(raw,'15',signed=True)
        if q==0:raise ValueError('SIGNED_VOLUME')
        return q
    optional_status='VERIFIED'
    if all(missing):
        net=signed_quantity();buy=max(net,0);sell=max(-net,0)
        volume_source='FID15_SIGNED';optional_status='ABSENT'
    elif any(missing):
        raise ValueError('PARTIAL_TRADE_FIELDS')
    else:
        try:
            buy=trade_int(explicit[0],'1316');sell=trade_int(explicit[1],'1315');net=trade_int(explicit[2],'1314',signed=True)
        except ValueError as exc:
            # Keep a separate FID15-only observation when optional fields
            # are not parseable. Any parseable optional field must agree.
            net=signed_quantity();buy=max(net,0);sell=max(-net,0)
            for value,fid,expected,signed in zip(explicit,('1316','1315','1314'),(buy,sell,net),(False,False,True)):
                try:actual=trade_int(value,fid,signed=signed)
                except ValueError:continue
                if actual!=expected:raise ValueError('TRADE_FIELD_CONFLICT')
            optional_status=str(exc);volume_source='FID15_SIGNED_OPTIONAL_UNVERIFIED'
        else:
            volume_source='FID1314_1315_1316'
            if raw is not None and raw!='':
                q=signed_quantity()
                if q!=net or abs(q)!=buy+sell:raise ValueError('TRADE_FIELD_CONFLICT')
    if buy+sell<=0 or buy+sell>cum or buy-sell!=net:raise ValueError('TRADE_ACCOUNTING')
    try:strength=decimal(v.get('228'))
    except ValueError:raise ValueError('NATIVE_DECIMAL_FID_228') from None
    if strength<=0:raise ValueError('STRENGTH')
    return dict(META,state='TRADE_EVENT_RESEARCH_ONLY',api_id='0B',symbol=symbol,session_day=session_day.isoformat(),
                observed_at=local(observed_at).isoformat(),trade_time=t.isoformat(),age_seconds=age,
                price_native=price,cumulative_volume_native=cum,buy_native=buy,sell_native=sell,net_native=net,
                strength_native_pct=str(strength),volume_source=volume_source,optional_trade_fields_status=optional_status,reported_exchange='KRX',reported_phase='INTRADAY',
                session_calendar_verified=False,stream_connected=False,sequence_verified=False)

def summarize_events(events):
    # Same symbol/day only. Strict increasing cumulative quantity rejects
    # duplicates/resets; jumps are gaps, never invented executions.
    if not isinstance(events,list) or not 2<=len(events)<=1000:raise ValueError('EVENT_WINDOW')
    if any(not isinstance(e,dict) or e.get('state')!='TRADE_EVENT_RESEARCH_ONLY' for e in events):raise ValueError('EVENT')
    if len({(e['symbol'],e['session_day']) for e in events})!=1:raise ValueError('EVENT_SCOPE')
    gaps=0
    for prev,cur in zip(events,events[1:]):
        delta=cur['cumulative_volume_native']-prev['cumulative_volume_native']
        if cur['trade_time']<prev['trade_time'] or delta<=0 or delta<cur['buy_native']+cur['sell_native']:raise ValueError('EVENT_SEQUENCE')
        gaps+=int(delta!=cur['buy_native']+cur['sell_native'])
    b=sum(e['buy_native'] for e in events);s=sum(e['sell_native'] for e in events)
    return dict(META,state='OBSERVED_EVENT_WINDOW_RESEARCH_ONLY',symbol=events[0]['symbol'],
                session_day=events[0]['session_day'],events=len(events),gap_transitions=gaps,
                observed_buy_native=b,observed_sell_native=s,observed_net_native=b-s,
                observed_buy_fraction=pct(Decimal(b)/(b+s)),
                complete_stream_verified=False,first_event_is_window_boundary=True,
                execution_signal=False)
