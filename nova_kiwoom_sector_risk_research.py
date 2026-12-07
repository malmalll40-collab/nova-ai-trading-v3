"""Offline Kiwoom sector, short-sale and stock-lending research adapters.

Documented APIs: ka10051 sector investor net buying; ka10014 short-sale
transactions; ka20068 per-stock lending trends. No network calls, credential
access, storage, market recommendations, or orders. The response does not
independently establish publication time, exchange scope or unit consistency.
Source: https://openapi.kiwoom.com/m/guide/apiguide
"""
from datetime import date
from decimal import Decimal
import re

META=dict(provider='KIWOOM',scope_verified=False,unit_verified=False,
          historical_availability_verified=False,research_only=True,
          signal_authorized=False,orders_enabled=False)
WINDOW=5

def integer(v,*,signed=False):
    if type(v) not in (str,int) or not re.fullmatch(r'[+-]?\d{1,18}' if signed else r'\+?\d{1,18}',str(v)):
        raise ValueError('NATIVE_INTEGER')
    return int(v)

def decimal(v,*,signed=False):
    if type(v) not in (str,int) or not re.fullmatch(r'[+-]?\d{1,12}(?:\.\d{1,6})?' if signed else r'\+?\d{1,12}(?:\.\d{1,6})?',str(v)):
        raise ValueError('NATIVE_DECIMAL')
    return Decimal(str(v))

def rows(payload,key,limit=1000):
    if not isinstance(payload,dict) or type(payload.get('return_code')) is not int or payload['return_code']!=0:
        raise ValueError('RESPONSE')
    r=payload.get(key)
    if not isinstance(r,list) or not 0<len(r)<=limit or not all(isinstance(x,dict) for x in r):
        raise ValueError('ROWS')
    return r

def dated_rows(payload,key,days,today):
    if type(today) is not date or not isinstance(days,(list,tuple)) or len(days)!=WINDOW or any(type(d) is not date or d>=today for d in days) or list(days)!=sorted(set(days)):
        raise ValueError('SESSION_WINDOW')
    wanted={d.strftime('%Y%m%d') for d in days};seen={}
    for r in rows(payload,key):
        stamp=r.get('dt')
        if not isinstance(stamp,str) or not re.fullmatch(r'\d{8}',stamp):raise ValueError('DATE')
        date.fromisoformat(stamp)
        if stamp not in wanted or stamp in seen:raise ValueError('DATE_SCOPE')
        seen[stamp]=r
    if set(seen)!=wanted:raise ValueError('MISSING_SESSION')
    return [(d.isoformat(),seen[d.strftime('%Y%m%d')]) for d in days]

def short_sale(payload,days,today):
    series=[]
    for day,r in dated_rows(payload,'shrts_trnsn',days,today):
        volume=integer(r.get('trde_qty'));short=integer(r.get('shrts_qty'))
        native_ratio=decimal(r.get('trde_wght'))
        if volume<=0 or short>volume or not 0<=native_ratio<=100:raise ValueError('SHORT_VOLUME_OR_RATIO')
        # Compare native quantities without claiming an independently verified venue.
        ratio=Decimal(short)*100/volume
        series.append(dict(day=day,volume_native=volume,short_volume_native=short,
                           provider_ratio_native=str(native_ratio),
                           calculated_ratio_pct=str(ratio.quantize(Decimal('.0001'))),
                           ratio_abs_difference_points=str(abs(native_ratio-ratio).quantize(Decimal('.0001')))))
    last=Decimal(series[-1]['calculated_ratio_pct'])
    first=Decimal(series[0]['calculated_ratio_pct'])
    total_volume=sum(r['volume_native'] for r in series)
    total_short=sum(r['short_volume_native'] for r in series)
    return dict(META,state='SHORT_TRANSACTION_RESEARCH_ONLY',api_id='ka10014',asof=days[-1].isoformat(),
                series=series,weighted_ratio5_pct=str((Decimal(total_short)*100/total_volume).quantize(Decimal('.0001'))),
                change5_points=str(last-first),short_balance_available=False,
                cumulative_short_volume_not_balance=True)

def stock_lending(payload,days,today):
    series=[]
    for day,r in dated_rows(payload,'dbrt_trde_trnsn',days,today):
        borrow=integer(r.get('dbrt_trde_cntrcnt'));repay=integer(r.get('dbrt_trde_rpy'));balance=integer(r.get('rmnd'))
        series.append(dict(day=day,borrow_native=borrow,repay_native=repay,balance_native=balance,net_native=borrow-repay))
    chain=[series[i]['balance_native']-series[i-1]['balance_native']==series[i]['net_native'] for i in range(1,WINDOW)]
    return dict(META,state='LENDING_RESEARCH_ONLY',api_id='ka20068',asof=days[-1].isoformat(),
                series=series,net_borrow5_native=sum(r['net_native'] for r in series),
                balance_change5_native=series[-1]['balance_native']-series[0]['balance_native'],
                balance_chain_matching_transitions=sum(chain),balance_chain_transitions=len(chain),
                balance_is_short_interest=False,short_covering_inferred=False)

def sector_snapshot(payload,*,requested_day,today,market,exchange='KRX'):
    """Single requested snapshot. No historical timestamp or membership claim."""
    if type(requested_day) is not date or type(today) is not date or requested_day>=today or market not in ('KOSPI','KOSDAQ') or exchange!='KRX':
        raise ValueError('REQUEST_SCOPE')
    series=[];seen=set()
    for r in rows(payload,'inds_netprps',limit=200):
        code=r.get('inds_cd');name=r.get('inds_nm')
        if not isinstance(code,str) or not re.fullmatch(r'[A-Za-z0-9]{1,20}',code) or code in seen or not isinstance(name,str) or not name.strip() or len(name)>80:
            raise ValueError('SECTOR_IDENTITY')
        seen.add(code)
        foreign=integer(r.get('frgnr_netprps'),signed=True)
        institution=integer(r.get('orgn_netprps'),signed=True)
        change=decimal(r.get('flu_rt'),signed=True)
        series.append(dict(code=code,name=name,foreign_native=foreign,institution_native=institution,
                           change_pct=str(change),joint_positive=foreign>0 and institution>0))
    return dict(META,state='SECTOR_SNAPSHOT_RESEARCH_ONLY',api_id='ka10051',
                requested_day=requested_day.isoformat(),requested_market=market,requested_exchange=exchange,
                response_day_verified=False,industry_membership_verified=False,coverage_verified=False,
                rows=series,joint_positive_count=sum(r['joint_positive'] for r in series),
                industry_rotation_signal=False)

def relative_strength(stock,sector,market):
    """Input tuples of (ISO date, positive level); strict same-date comparison.
    No claim that a stock belongs to the supplied industry or that prices are adjusted.
    """
    def parse(a):
        if not isinstance(a,(list,tuple)) or len(a)!=WINDOW+1:raise ValueError('RETURN_WINDOW')
        d=[];p=[]
        for day,value in a:
            if type(day) is not str or date.fromisoformat(day).isoformat()!=day:raise ValueError('DATE')
            v=decimal(value)
            if v<=0:raise ValueError('PRICE')
            d.append(day);p.append(v)
        if d!=sorted(set(d)):raise ValueError('DATE_SCOPE')
        return d,(p[-1]/p[0]-1)*100
    ds,s=parse(stock);di,i=parse(sector);dm,m=parse(market)
    if ds!=di or ds!=dm:raise ValueError('ALIGNMENT')
    return dict(META,state='RELATIVE_STRENGTH_RESEARCH_ONLY',asof=ds[-1],sessions=WINDOW+1,
                stock_return_pct=str(s.quantize(Decimal('.0001'))),
                sector_return_pct=str(i.quantize(Decimal('.0001'))),
                market_return_pct=str(m.quantize(Decimal('.0001'))),
                stock_minus_sector_points=str((s-i).quantize(Decimal('.0001'))),
                sector_minus_market_points=str((i-m).quantize(Decimal('.0001'))),
                industry_membership_verified=False,adjustment_verified=False)
