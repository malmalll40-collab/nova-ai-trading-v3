"""Chart-only provisional daily bar; never used for decisions."""
from datetime import time
import math
import pandas as pd
from market_sessions import krx_session, KST, chart_probe_allowed
from daily_settlement_guard import SETTLEMENT_AFTER
from completed_session import completed_swing_bars
from krx_calendar_verified import get_krx_calendar


def display_daily(raw, completed, now, *, schedule=None, integrity=None):
    now = now.astimezone(KST)
    result = completed.copy()
    meta = {'status': 'NOT_AVAILABLE', 'date': None, 'scope': 'KIS native J OHLCV; 정규장 확정봉 아님'}
    if raw.empty:
        return result, meta
    fallback = unverified_latest_daily(raw, completed, now, integrity)
    if fallback is not None:
        return fallback
    if now.time() >= SETTLEMENT_AFTER:
        return result, meta
    schedule = krx_session(now) if schedule is None else schedule
    if not chart_probe_allowed(now, schedule, provisional=True):
        return result, meta
    today = now.date()
    latest = pd.Timestamp(raw.index[-1])
    if latest.tz is not None:
        latest = latest.tz_convert(KST)
    if latest.date() != today or (not result.empty and pd.Timestamp(result.index[-1]).date() >= today):
        return result, meta
    try:
        o,h,l,c,v = (float(raw.iloc[-1][k]) for k in ('Open','High','Low','Close','Volume'))
    except (KeyError, TypeError, ValueError):
        return result, meta
    if not all(math.isfinite(x) for x in (o,h,l,c,v)) or min(o,h,l,c,v)<=0 or h<max(o,c) or l>min(o,c):
        return result, meta
    result = pd.concat([result,raw.iloc[-1:].copy()])
    meta.update(status='PROVISIONAL', date=today.isoformat(), session_open=bool(schedule.get('is_open')), analysis_excluded=True, calendar_verified=bool(schedule.get('calendar_verified')), calendar_error_code=schedule.get('calendar_error_code'))
    return result, meta


def unverified_latest_daily(raw, completed, now, integrity):
    """A completed session's *native* candle is a visual reference, never a verified signal input."""
    if not isinstance(integrity, dict) or integrity.get('state') != 'UNVERIFIED' or integrity.get('signal_hold') is not True or integrity.get('verified') is not False:
        return None
    if integrity.get('independent_reference_ohlc') is not None or 'KIS_REGULAR_COVERAGE_INCOMPLETE' not in (integrity.get('errors') or []):
        return None
    coverage=(integrity.get('minute_coverage') or {}).get('reason')
    if coverage not in (None,'COVERAGE_MISSING','QUERY_FAILED','INVALID_RESPONSE','SESSION_UNAVAILABLE'):
        return None  # Conflicting or invalid minute data must remain quarantined.
    if raw.empty or completed.empty:
        return None
    try:
        now=now.astimezone(KST)
        dates=[pd.Timestamp(x).date() for x in raw.index]
        if dates != sorted(set(dates)) or len(raw)!=len(completed)+1 or not raw.index[:-1].equals(completed.index):
            return None
        latest=dates[-1]
        if latest==now.date() and now.time()<SETTLEMENT_AFTER:
            return None
        if integrity.get('rejected_date')!=latest.isoformat() or integrity.get('latest_date')!=latest.isoformat():
            return None
        _,session=completed_swing_bars(raw,now=now)
        if session.get('calendar_verified') is not True or session.get('stale') is not False or session.get('expected_completed_session')!=latest.isoformat():
            return None
        cal=get_krx_calendar(now.date())
        sessions=[x.strftime('%Y-%m-%d') for x in cal.sessions_in_range(dates[-2].isoformat(),latest.isoformat())]
        if sessions!=[dates[-2].isoformat(),latest.isoformat()]:
            return None
        o,h,l,c,v=(float(raw.iloc[-1][k]) for k in ('Open','High','Low','Close','Volume'))
        if not all(math.isfinite(x) for x in (o,h,l,c,v)) or not 0<l<=min(o,c)<=max(o,c)<=h or v<=0 or not v.is_integer():
            return None
        return pd.concat([completed.copy(),raw.iloc[-1:].copy()]), {
            'status':'UNVERIFIED_COMPLETED','date':latest.isoformat(),
            'scope':'KIS 원본 일봉 · 정규장 OHLCV 검증 미완료',
            'analysis_excluded':True,'calendar_verified':True,'session_open':False,
            'orders_enabled':False,'regular_volume_verified':False}
    except Exception:
        return None
