"""Offline research-only comparator for completed KRX regular-session raw OHLCV.

Kiwoom official ka11081: /api/dostk/chart, six-digit KRX code,
upd_stkpc_tp=0, result_list; prices KRW, volume shares.
No network, database writes, fallback, or signal promotion.
"""
from datetime import date
import re

FIELDS=('open','high','low','close','volume')
SOURCES=('KRX','KIS','KIWOOM')
SCOPE='KRX_REGULAR_RAW'

def _integer(value):
    if type(value) not in (int,str) or not re.fullmatch(r'\+?\d{1,18}',str(value)):
        raise ValueError('INTEGER')
    return int(value)

def _bar(row):
    values={k:_integer(row[k]) for k in FIELDS}
    o,h,l,c,v=(values[k] for k in FIELDS)
    if not (0<l<=min(o,c)<=max(o,c)<=h and v>0):
        raise ValueError('OHLCV')
    return values

def parse_kiwoom(payload,*,symbol,session_date):
    """Parse an explicitly requested ka11081 raw KRX response; no scope proof implied."""
    if not isinstance(symbol,str) or not re.fullmatch(r'\d{6}',symbol) or type(session_date) is not date:
        raise ValueError('REQUEST')
    if not isinstance(payload,dict) or type(payload.get('return_code')) is not int or payload['return_code']!=0 or payload.get('stk_cd')!=symbol:
        raise ValueError('RESPONSE')
    rows=payload.get('result_list')
    if not isinstance(rows,list) or not 0<len(rows)<=1000:
        raise ValueError('ROWS')
    wanted=session_date.strftime('%Y%m%d')
    seen=set();match=None
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('dt'),str) or not re.fullmatch(r'\d{8}',row['dt']):
            raise ValueError('DATE')
        stamp=row['dt'];date.fromisoformat(stamp)
        if stamp>wanted or stamp in seen:
            raise ValueError('DATE_SCOPE')
        seen.add(stamp)
        if stamp==wanted:
            match=row
    if match is None:
        raise ValueError('MISSING_SESSION')
    # Refuse negative/signed-down prices rather than silently stripping signs.
    return _bar(dict(zip(FIELDS,[match.get(k) for k in ('open_pric','high_pric','low_pric','cur_prc','trde_qty')])))

def compare(records,*,symbol,session_date,latest_published):
    """Require independently established comparable scope for all three providers.

    Inputs are explicitly normalized upstream. This function does not certify
    their provenance or enable a trade or live data promotion.
    """
    report=dict(research_only=True,live_promotion_authorized=False,orders_enabled=False,matched=False)
    if type(session_date) is not date or type(latest_published) is not date or session_date>latest_published or not isinstance(symbol,str) or not re.fullmatch(r'\d{6}',symbol):
        return dict(report,state='INVALID_REQUEST')
    if not isinstance(records,dict) or set(records)!=set(SOURCES):
        return dict(report,state='MISSING_SOURCE')
    bars={}
    for src in SOURCES:
        r=records[src]
        if not isinstance(r,dict) or r.get('source')!=src or r.get('symbol')!=symbol or r.get('session_date')!=session_date.isoformat() or r.get('scope')!=SCOPE or r.get('scope_verified') is not True or r.get('completed') is not True:
            return dict(report,state='UNVERIFIED_SCOPE',source=src)
        try:bars[src]=_bar(r)
        except (ValueError,KeyError,TypeError):return dict(report,state='INVALID_BAR',source=src)
    mismatch={src:[k for k in FIELDS if bars[src][k]!=bars['KRX'][k]] for src in ('KIS','KIWOOM')}
    return dict(report,state='EXACT_MATCH' if not any(mismatch.values()) else 'MISMATCH',
                matched=not any(mismatch.values()),mismatch_fields=mismatch)


def diagnose_values(krx,kis,kiwoom):
    """Numerical comparison only. Matching brokers are not scope proof."""
    a,b,c=map(_bar,(krx,kis,kiwoom))
    differences={src:[k for k in FIELDS if row[k]!=c[k]]
                 for src,row in (('KRX',a),('KIS',b))}
    delta=a['volume']-c['volume']
    state='ALL_VALUES_MATCH' if not any(differences.values()) else 'VALUES_DIFFER'
    if not differences['KIS'] and differences['KRX']==['volume']:
        state='TWO_BROKERS_MATCH_KRX_VOLUME_DIFF'
    return dict(value_comparison_state=state,mismatch_fields=differences,
                krx_minus_kiwoom_volume=delta,
                krx_relative_volume_difference_pct=round(100*delta/a['volume'],6),
                session_scope_verified=False,volume_difference_cause_verified=False,
                research_only=True,live_promotion_authorized=False,orders_enabled=False)
