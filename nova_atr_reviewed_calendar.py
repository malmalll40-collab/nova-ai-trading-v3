"""ATR-only reviewed historical closure correction. Does not change operating calendar."""
from datetime import date
from krx_calendar_verified import get_krx_session_dates
CLOSED=frozenset((date(2026,6,3),date(2026,7,17)))
def reviewed_sessions(start,end):
    # KRX May 20, 2026 announcement, reported by MBC and NewsPim.
    # Exact exceptions only; never infer missing sessions from missing price rows.
    return tuple(d for d in get_krx_session_dates(start,end) if d not in CLOSED)
