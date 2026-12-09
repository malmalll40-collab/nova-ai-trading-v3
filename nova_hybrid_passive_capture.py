"""Reuse verified latest KIS regular bars already obtained by user requests.
Existing archive opt-in and integrity rules still apply; no broker request here.
"""
from datetime import datetime,time
import re
from recommendation_freshness import targets,clock
from kis_daily_archive import save_regular
from krx_calendar_verified import get_krx_calendar

def capture_latest(symbol,bars,report,now,*,source):
    try:
        if source not in ('scan','chart') or not re.fullmatch(r'[0-9]{6}[.]K[SQ]',symbol):return 'SKIPPED'
        if not isinstance(report,dict) or report.get('verified') is not True or report.get('signal_hold') is not False or report.get('regular_volume_verified') is not True or report.get('archive_reused') or report.get('verification_basis')!='KIS_REGULAR_MINUTE' or (report.get('minute_coverage') or {}).get('zero_proofs'):return 'SKIPPED'
        if source=='scan' and ((report.get('scan_cache') or {}).get('state')=='HIT' or (report.get('raw_scan_freshness') or {}).get('stale') is not False):return 'SKIPPED'
        moment=clock(now)
        target=targets(moment)
        day=target.get('completed')
        if not target.get('calendar_verified') or not day or bars.empty:return 'SKIPPED'
        actual=bars.index[-1].date().strftime('%Y%m%d')
        if report.get('latest_date','').replace('-','')!=actual:return 'SKIPPED'
        if source=='scan':
            if report.get('scan_asof')!=actual:return 'SKIPPED'
            if actual!=day:
                # The official as-of scan can still use the preceding session
                # after today's close. Persist only the already verified regular
                # bar, not a recommendation or an unverified current-day bar.
                completed=datetime.strptime(day,'%Y%m%d').date()
                prior=datetime.strptime(actual,'%Y%m%d').date()
                raw=report.get('raw_scan_freshness') or {}
                if not 0<(completed-prior).days<=6 or not 0<=(moment.date()-prior).days<=6:return 'SKIPPED'
                if raw.get('asof')!=prior.isoformat() or raw.get('state') not in ('ASOF_ALIGNED','T_PLUS_ONE_ALIGNED') or type(raw.get('session_gap')) is not int or raw['session_gap'] not in (0,1):return 'SKIPPED'
                cal=get_krx_calendar(completed)
                if not cal.is_session(completed.isoformat()) or cal.previous_session(completed.isoformat()).date()!=prior:return 'SKIPPED'
        elif actual!=day:return 'SKIPPED'
        if actual==moment.strftime('%Y%m%d') and moment.time()<time(18):return 'SKIPPED'
        return save_regular(symbol,bars,report)
    except Exception:
        return 'WRITE_FAILED'
