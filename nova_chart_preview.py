"""KIS native daily chart diagnostics; NOT the frozen MAX model or a trade signal."""
from datetime import datetime,time
import math
import pandas as pd
from market_sessions import KST
from completed_session import completed_swing_bars
from krx_calendar_verified import get_krx_calendar

def volume_comparison(native,integrity):
    """Diagnostic relations only; missing cumulative evidence stays unknown."""
    from kis_zero_gap import nonnegative_int
    def positive(v):
        n=nonnegative_int(v)
        return n if n and n>0 else None
    def relation(a,b):
        a,b=positive(a),positive(b)
        return 'UNAVAILABLE' if a is None or b is None else 'MATCH' if a==b else 'LOWER' if a<b else 'HIGHER'
    ref=integrity.get('independent_reference_ohlc') or {}
    minute=ref.get('Volume') if integrity.get('regular_volume_verified') is True else None
    detail=integrity.get('minute_coverage') or {}
    cumulative=detail.get('closing_cumulative_volume') if detail.get('reason')=='VERIFIED' and not integrity.get('archive_reused') else None
    return dict(minute_vs_native=relation(minute,native),minute_vs_close_cumulative=relation(minute,cumulative),
                native_vs_close_cumulative=relation(native,cumulative),krx_comparison='UNAVAILABLE',
                volume_scope_verified=False,extra_provider_calls=0)

def evaluate(raw,integrity,now):
    out=dict(state='BLOCKED',day=None,kind='KIS_CHART_PREVIEW_ONLY',basis='KIS_NATIVE_ADJUSTED_DAILY',
             model_executed=False,activation_authorized=False,orders_enabled=False,
             prospective_receipt=False,extra_provider_calls=0,krx_confirmed=False,
             historical_scope_verified=False,volume_scope_verified=False,metrics=None)
    try:
        if not isinstance(now,datetime) or now.utcoffset() is None:return dict(out,reason='CLOCK_UNKNOWN')
        now=now.astimezone(KST)
        bars,session=completed_swing_bars(raw,now=now)
        if session.get('calendar_verified') is not True or session.get('stale') is not False:
            return dict(out,reason='LATEST_SESSION_UNAVAILABLE')
        target=session['expected_completed_session'];out['day']=target
        if target==now.date().isoformat() and now.time()<time(18):
            return dict(out,reason='SETTLEMENT_PENDING')
        if not isinstance(integrity,dict) or integrity.get('verified') is not True or integrity.get('signal_hold') is not False or integrity.get('latest_date')!=target:
            return dict(out,reason='LATEST_KIS_INTEGRITY_HOLD')
        ref=integrity.get('independent_reference_ohlc')
        if not isinstance(ref,dict):return dict(out,reason='REGULAR_REFERENCE_UNAVAILABLE')
        cols=['Open','High','Low','Close','Volume']
        if len(bars)<21:return dict(out,reason='INSUFFICIENT_HISTORY')
        recent=bars.iloc[-21:]
        labels=[pd.Timestamp(x).date().isoformat() for x in recent.index]
        cal=get_krx_calendar(now.date())
        expected=[x.strftime('%Y-%m-%d') for x in cal.sessions_in_range(labels[0],target)]
        if labels!=expected or len(set(labels))!=21 or labels[-1]!=target:
            return dict(out,reason='HISTORY_GAP_OR_DUPLICATE')
        values=[]
        for _,row in recent.iterrows():
            o,h,l,c,v=(float(row[k]) for k in cols)
            if not all(math.isfinite(x) for x in (o,h,l,c,v)) or not 0<l<=min(o,c)<=max(o,c)<=h or v<=0 or not v.is_integer():
                return dict(out,reason='INVALID_BAR')
            values.append((o,h,l,c,v))
        o,h,l,c,v=values[-1]
        audit=volume_comparison(v,integrity)
        out['volume_comparison']=audit
        import logging
        logging.getLogger('uvicorn.error').info(
            'NOVA_KIS_VOLUME_BASIS minute_vs_native=%s minute_vs_close_cumulative=%s native_vs_close_cumulative=%s',
            audit['minute_vs_native'],audit['minute_vs_close_cumulative'],audit['native_vs_close_cumulative'])
        mismatches=[k for k,x in zip(cols[:4],(o,h,l,c)) if float(ref[k])!=x]
        if mismatches:
            # The native series may have a different session or adjustment basis.
            # Report only bounded field names, never symbol or OHLC values.
            reconstructed=integrity.get('session_reconstructed') is True
            logging.getLogger('uvicorn.error').info(
                'NOVA_KIS_PREVIEW_MISMATCH fields=%s regular_reconstructed=%s',
                ','.join(mismatches),reconstructed)
            return dict(out,reason='NATIVE_REGULAR_PRICE_MISMATCH',
                        price_mismatch_fields=mismatches,
                        regular_session_reconstructed=reconstructed)
        prior_high=max(x[1] for x in values[:-1]);avg_vol=sum(x[4] for x in values[:-1])/20
        metrics=dict(return_1d_pct=round(100*(c/values[-2][3]-1),4),
                     return_5d_pct=round(100*(c/values[-6][3]-1),4),
                     return_20d_pct=round(100*(c/values[0][3]-1),4),
                     prior_20d_high_distance_pct=round(100*(c/prior_high-1),4),
                     native_volume_ratio_20d=round(v/avg_vol,4))
        if not all(math.isfinite(x) for x in metrics.values()):return dict(out,reason='INVALID_METRICS')
        return dict(out,state='PREVIEW_ONLY',reason=None,metrics=metrics,latest_ohlc_matches_kis_regular=True,
                    latest_native_volume_matches_regular=(integrity.get('regular_volume_verified') is True and ref.get('Volume')==v),
                    processed_at=now.isoformat(timespec='seconds'))
    except Exception:
        return dict(out,reason='PREVIEW_UNAVAILABLE')

# Log only a bounded state, date and reason. Never log symbol, prices, or broker payload.
LOG_REASONS=frozenset(('CLOCK_UNKNOWN','LATEST_SESSION_UNAVAILABLE','SETTLEMENT_PENDING',
    'LATEST_KIS_INTEGRITY_HOLD','REGULAR_REFERENCE_UNAVAILABLE','INSUFFICIENT_HISTORY',
    'HISTORY_GAP_OR_DUPLICATE','INVALID_BAR','NATIVE_REGULAR_PRICE_MISMATCH',
    'INVALID_METRICS','PREVIEW_UNAVAILABLE'))

def diagnostic_fields(report):
    from datetime import date
    state=report.get('state')
    if state not in ('PREVIEW_ONLY','BLOCKED'):state='BLOCKED'
    reason=report.get('reason')
    reason='NONE' if state=='PREVIEW_ONLY' and reason is None else reason if isinstance(reason,str) and reason in LOG_REASONS else 'UNKNOWN'
    day=report.get('day')
    try:
        day=day if isinstance(day,str) and len(day)==10 and date.fromisoformat(day).isoformat()==day else 'UNKNOWN'
    except ValueError:day='UNKNOWN'
    return state,day,reason
