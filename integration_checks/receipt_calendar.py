"""Rebuild the UI-only calendar from the exact research policies without DB access."""
from datetime import date, timedelta
from pathlib import Path
from time import monotonic
import json
import sys

from krx_calendar_verified import get_krx_session_dates
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_breadth_forward_snapshot import FIRST, MAX_SESSIONS
from nova_breadth_forward_outcomes import session_open
from nova_evolution_forward_contract import ANCHOR, POLICY
from nova_rre_future_window import START
from nova_unified_signal_forward import FIRST as UNIFIED

FILE = Path(__file__).resolve().parents[1] / "nova_receipt_sessions.json"


def generate():
    begin = monotonic()
    window = get_krx_session_dates(FIRST, FIRST + timedelta(days=150))[:MAX_SESSIONS]
    assert len(window) == MAX_SESSIONS and window[0] == FIRST
    sessions = reviewed_sessions(ANCHOR, window[-1] + timedelta(days=21))
    assert sessions[0] == ANCHOR
    opens = [session_open(d) for d in window]
    assert [t.date() for t in opens] == list(window)
    print("Receipt calendar source seconds", round(monotonic()-begin, 3))
    return dict(openings=[t.isoformat() for t in opens],
                anchors=[d.isoformat() for d in sessions[::POLICY["step_sessions"]]],
                rre_first_entry=next(d.isoformat() for d in sessions if d > date.fromisoformat(START)),
                unified_first_entry=next(d.isoformat() for d in sessions if d > date.fromisoformat(UNIFIED)))


if __name__ == "__main__":
    expected = generate()
    if sys.argv[1:] == ["--write"]:
        FILE.write_text(json.dumps(expected, indent=2) + "\n")
    else:
        assert json.loads(FILE.read_text()) == expected
        import nova_research_receipts as view
        from nova_breadth_forward_outcomes import observation_progress
        from unittest.mock import patch

        opens, anchors, _ = view._display_calendar()
        dates = list(opens)
        for d in (ANCHOR, dates[-1]):
            assert view.calendar_context(d) == view._source_context(d)
        checks = 0
        with patch.object(view, "_source_progress", side_effect=AssertionError), \
             patch.object(view, "_source_context", side_effect=AssertionError):
            for d, start in opens.items():
                assert view.calendar_context(d)["evolution_next"] == next(
                    day.isoformat() for day in anchors if day >= d)
                for t in (start - timedelta(seconds=1), start):
                    for stored in (set(), {d}, {k for k in dates if k < d}):
                        ref = observation_progress(dates, stored, t)
                        result = view.breadth_progress(t, list(stored))
                        assert result == dict(due=ref["due_sessions"], missing=ref["missing_sessions"],
                                              next_day=ref["next_unopened_date"])
                        checks += 1
        assert view._for_date(dates[-1] + timedelta(days=1)) is None
        assert view._for_date(dates[0] - timedelta(days=1)) is None
        print("RECEIPT_CALENDAR_PARITY_OK", checks)
