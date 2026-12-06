"""Bounded price-only hybrid pilot. No signal, ranking, provider calls or DB writes.

Caller must authenticate KRX and KIS input provenance and exchange sessions.
A matching historical chain is not evidence of today's corporate-action status.
"""
from datetime import date
import math
import re

def evaluate(symbol, sessions, history, regular):
    out=dict(version='NOVA-HYBRID-PRICE-PILOT-V1',symbol=symbol,
             status='BLOCKED',day=None,metrics=None,research_only=True,
             model_executed=False,orders_enabled=False,activation_authorized=False,
             selection_authorized=False,krx_latest_confirmed=False,
             latest_corporate_action_verified=False,volume_used=False,
             extra_provider_calls=0)
    try:
        if not isinstance(symbol,str) or not re.fullmatch(r'[0-9]{6}\\.K[SQ]',symbol):
            return dict(out,reason='SYMBOL')
        if len(sessions)!=6 or list(sessions)!=sorted(set(sessions)) or any(date.fromisoformat(d).isoformat()!=d for d in sessions):
            return dict(out,reason='SESSION_WINDOW')
        out['day']=sessions[-1]
        if len(history)!=5 or [r['day'] for r in history]!=list(sessions[:-1]):
            return dict(out,reason='HISTORY_GAP')
        if any(r['symbol']!=symbol for r in history) or regular['symbol']!=symbol or regular['day']!=sessions[-1]:
            return dict(out,reason='IDENTITY')
        if regular.get('basis')!='KIS_REGULAR_MINUTE':
            return dict(out,reason='REGULAR_BASIS')
        def price(x):
            v=float(x)
            if isinstance(x,bool) or not math.isfinite(v) or v<=0:raise ValueError('price')
            return v
        def ohlc(r):
            o,h,l,c=[price(r[k]) for k in ('Open','High','Low','Close')]
            if not l<=min(o,c)<=max(o,c)<=h:raise ValueError('range')
            return o,h,l,c
        old=[ohlc(r) for r in history];last=ohlc(regular['ohlcv'])
        shares=[price(r['shares']) for r in history]
        if any(not v.is_integer() for v in shares) or len(set(shares))!=1:
            return dict(out,reason='HISTORY_SHARE_CHANGE')
        for i,r in enumerate(history[1:],1):
            delta=float(r['delta'])
            if not math.isfinite(delta) or old[i][3]-delta!=old[i-1][3]:
                return dict(out,reason='HISTORY_PRICE_CHAIN')
        c=last[3]
        metrics=dict(return_1d_pct=round(100*(c/old[-1][3]-1),4),
                     return_5d_pct=round(100*(c/old[0][3]-1),4),
                     prior_5d_high_distance_pct=round(100*(c/max(r[1] for r in old)-1),4))
        if not all(math.isfinite(v) for v in metrics.values()):raise ValueError('metrics')
        return dict(out,status='PRICE_PREVIEW_ONLY',reason=None,metrics=metrics)
    except (KeyError,TypeError,ValueError,OverflowError,AttributeError):
        return dict(out,reason='INVALID_INPUT')
