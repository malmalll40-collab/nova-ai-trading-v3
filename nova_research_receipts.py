"""Read-only, aggregate-only evidence inventory. No symbol, trade or outcome data."""
from contextlib import nullcontext
import logging
from time import monotonic
from datetime import date, datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path
from zoneinfo import ZoneInfo

# All identifiers are constants. Never accept a caller-supplied table or role.
LANES = (
    ("atr", "nova_atr_forward_v1.evidence", "entry_day"),
    ("atr_down", "nova_atr_down_v1.evidence", "entry_day"),
    ("evolution", "nova_evolution_forward_v1.evidence", "entry_day"),
    ("breadth", "nova_breadth_forward_v1.evidence", "entry_day"),
    ("paper", "nova_paper_depth_v1.entry_evidence", "entry_day"),
    ("unified", "nova_unified_forward_v1.daily_review", "decision_day"),
    ("rre", "nova_rre_commitment_v1.receipt", "entry_day"),
)
KST = ZoneInfo("Asia/Seoul")


@lru_cache(maxsize=1)
def _display_calendar():
    # Only the exchange schedule is static. Counts, due status and missing days
    # are evaluated against the current read-only database snapshot.
    try:
        data = json.loads(Path(__file__).with_name("nova_receipt_sessions.json").read_text())
        opens = tuple(datetime.fromisoformat(s) for s in data["openings"])
        dates = tuple(t.date() for t in opens)
        anchors = tuple(date.fromisoformat(s) for s in data["anchors"])
        if (len(dates) != 60 or tuple(sorted(set(dates))) != dates or
                any(t.utcoffset() != timedelta(hours=9) for t in opens) or
                not anchors or tuple(sorted(set(anchors))) != anchors or anchors[-1] < dates[-1]):
            return None
        entries = {k: date.fromisoformat(data[k]).isoformat()
                   for k in ("rre_first_entry", "unified_first_entry")}
        return dict(zip(dates, opens)), anchors, entries
    except (ValueError, OSError, KeyError, TypeError):
        return None


def _for_date(day):
    info = _display_calendar()
    if info and min(info[0]) <= day <= max(info[0]):
        return info
    return None


def calendar_context(today):
    info = _for_date(today)
    if info:
        _, anchors, entries = info
        return dict(entries, evolution_next=next(d.isoformat() for d in anchors if d >= today))
    return _source_context(today)


def _source_context(today):
    from nova_atr_reviewed_calendar import reviewed_sessions
    from nova_evolution_forward_contract import ANCHOR, POLICY
    from nova_rre_future_window import START
    from nova_unified_signal_forward import FIRST
    sessions = reviewed_sessions(ANCHOR, max(today, ANCHOR) + timedelta(days=21))
    if not sessions or sessions[0] != ANCHOR:
        raise ValueError("ANCHOR")
    return dict(evolution_next=next(d.isoformat() for d in sessions[::POLICY["step_sessions"]] if d >= today),
                rre_first_entry=next(d.isoformat() for d in sessions if d > date.fromisoformat(START)),
                unified_first_entry=next(d.isoformat() for d in sessions if d > date.fromisoformat(FIRST)))


def breadth_progress(at, days):
    """Same frozen horizon and exchange opening rules as the independent audit."""
    info = _for_date(at.date())
    if info:
        opens = info[0]
        stored = set(days)
        if (len(stored) != len(days) or not stored.issubset(opens) or
                any(d > at.date() for d in stored)):
            raise ValueError("BREADTH_SCOPE")
        due = {d for d, opening in opens.items() if opening <= at or d in stored}
        return dict(due=len(due), missing=len(due-stored),
                    next_day=next((d.isoformat() for d in opens if d not in due), None))
    return _source_progress(at, days)


def _source_progress(at, days):
    from nova_breadth_forward_snapshot import FIRST, MAX_SESSIONS
    from nova_breadth_forward_outcomes import observation_progress
    from krx_calendar_verified import get_krx_session_dates
    window = get_krx_session_dates(FIRST, FIRST + timedelta(days=150))[:MAX_SESSIONS]
    if (len(window) != MAX_SESSIONS or window[0] != FIRST or
            list(window) != sorted(set(window)) or len(set(days)) != len(days) or
            not set(days).issubset(window)):
        raise ValueError("BREADTH_SCOPE")
    result = observation_progress(window, set(days), at)
    return dict(due=result["due_sessions"], missing=result["missing_sessions"],
                next_day=result["next_unopened_date"])


def _panel_sql(table):
    return f"""
        WITH r AS (SELECT digest=encode(sha256(packed),'hex') AS ok,
             convert_from(packed,'UTF8')::jsonb->'reports' AS reports
             FROM {table} ORDER BY entry_day DESC LIMIT 1)
        SELECT bool_and(ok) AND count(*)=2 AND count(DISTINCT market)=2,
               sum((v->>'eligible_history_count')::int),
               sum((v->>'panel_count')::int),sum(jsonb_array_length(v->'rows'))
        FROM r,jsonb_each(reports) AS t(market,v)
        WHERE market IN ('KOSPI','KOSDAQ')
          AND v ?& ARRAY['eligible_history_count','panel_count','rows']
          AND (v->>'eligible_history_count')::int BETWEEN 0 AND (v->>'panel_count')::int
          AND jsonb_array_length(v->'rows') <= (v->>'eligible_history_count')::int
    """


def _batch(conn):
    # Pipeline only the fixed reads. A single savepoint lets missing or protected
    # relations fall back to per-lane isolation in the same read-only snapshot.
    with conn.transaction():
        with conn.pipeline():
            counts = {k: conn.execute(f"SELECT count(*),max({d}) FROM {t}")
                      for k, t, d in LANES}
            panels = {k: conn.execute(_panel_sql(t)) for k, t, _ in LANES
                      if k in ("atr", "atr_down")}
            breadth = next(t for k, t, _ in LANES if k == "breadth")
            dates = conn.execute(
                f"SELECT entry_day FROM {breadth} ORDER BY entry_day LIMIT 61"
            )
        return {k: (cur.fetchone(), panels[k].fetchone() if k in panels else None,
                    [r[0] for r in dates.fetchall()] if k == "breadth" else None)
                for k, cur in counts.items()}


def inventory(conn):
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    conn.execute("SET LOCAL statement_timeout='2500ms'")
    name, at = conn.execute("SELECT current_database(),transaction_timestamp()").fetchone()
    if name != "nova_research":
        raise ValueError("DATABASE")
    at = at.astimezone(KST)
    try:
        calendar = calendar_context(at.date())
    except Exception:
        calendar = {}
    try:
        batch = _batch(conn)
    except Exception:
        logging.getLogger("uvicorn.error").warning("Research inventory using isolated reads")
        batch = None
    rows = []
    for key, table, day in LANES:
        try:
            # A missing or inaccessible lane cannot erase other verified counts.
            with (nullcontext() if batch is not None else conn.transaction()):
                count, last = batch[key][0] if batch is not None else conn.execute(
                    f"SELECT count(*),max({day}) FROM {table}"
                ).fetchone()
                if last is not None and not isinstance(last, date):
                    last = date.fromisoformat(str(last))
                if (count == 0) != (last is None) or (last and last > at.date()):
                    raise ValueError("RECEIPT_DATE")
                row = dict(key=key, count=count, last=last.isoformat() if last else None,
                           state="RECORDED" if count else "EMPTY")
                if key == "breadth":
                    # Keep the verified count visible if calendar or date access fails.
                    try:
                        with (nullcontext() if batch is not None else conn.transaction()):
                            dates = batch[key][2] if batch is not None else [r[0] for r in conn.execute(
                                f"SELECT entry_day FROM {table} ORDER BY entry_day LIMIT 61"
                            ).fetchall()]
                            if len(dates) != count or (dates and dates[-1] != last):
                                raise ValueError("BREADTH_ROWS")
                            row["coverage"] = breadth_progress(at, dates)
                    except Exception:
                        row["coverage"] = None
                if count and key in ("atr", "atr_down"):
                    if batch is not None:
                        ok, eligible, total, candidates = batch[key][1]
                    else:
                        ok, eligible, total, candidates = conn.execute(_panel_sql(table)).fetchone()
                    if not ok or None in (eligible, total, candidates) or total != 800:
                        row.update(state="INVALID")
                    else:
                        row.update(eligible=eligible, panel=total, candidates=candidates)
        except Exception:
            row = dict(key=key, state="UNAVAILABLE", count=None, last=None)
        rows.append(row)
    return dict(asof=at.isoformat(timespec="seconds"), lanes=rows, calendar=calendar,
                orders_enabled=False, signal_authorized=False, performance_verified=False)


def read(dsn):
    import psycopg
    if not dsn:
        raise ValueError("CONFIGURATION")
    # Same configured project and login, no role changes or writer credentials.
    start = monotonic()
    with psycopg.connect(dsn, dbname="nova_research", connect_timeout=4) as conn:
        connected = monotonic()
        result = inventory(conn)
    logging.getLogger("uvicorn.error").info(
        "Research inventory connect_ms=%d total_ms=%d",
        (connected-start)*1000, (monotonic()-start)*1000,
    )
    return result
