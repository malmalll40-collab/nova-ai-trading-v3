"""Reuse verified latest KIS regular bars already obtained by user requests.
Existing archive opt-in and integrity rules still apply; no broker request here.
"""
from datetime import time
import re
from recommendation_freshness import targets,clock
from kis_daily_archive import save_regular

def capture_latest(symbol,bars,report,now,*,source):
    try:
        if source not in ('scan','chart') or not re.fullmatch(r'[0-9]{6}[.]K[SQ]',symbol):return 'SKIPPED'
        if not isinstance(report,dict) or report.get('verified') is not True or report.get('signal_hold') is not False or report.get('regular_volume_verified') is not True or report.get('archive_reused') or report.get('verification_basis')!='KIS_REGULAR_MINUTE' or (report.get('minute_coverage') or {}).get('zero_proofs'):return 'SKIPPED'
        if source=='scan' and ((report.get('scan_cache') or {}).get('state')=='HIT' or (report.get('raw_scan_freshness') or {}).get('stale') is not False):return 'SKIPPED'
        moment=clock(now)
        target=targets(moment)
        day=target.get('completed')
        if not target.get('calendar_verified') or not day or bars.empty or report.get('latest_date','').replace('-','')!=day or bars.index[-1].date().strftime('%Y%m%d')!=day:return 'SKIPPED'
        if day==moment.strftime('%Y%m%d') and moment.time()<time(18):return 'SKIPPED'
        if source=='scan' and report.get('scan_asof')!=day:return 'SKIPPED'
        return save_regular(symbol,bars,report)
    except Exception:
        return 'WRITE_FAILED'
