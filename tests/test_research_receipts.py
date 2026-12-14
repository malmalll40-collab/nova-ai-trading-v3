from contextlib import nullcontext
from datetime import date, datetime
import pytest

import nova_research_receipts as receipts

class Database:
    def __init__(self, name="nova_research", digest=True):
        self.name, self.digest, self.commands = name, digest, []

    def transaction(self):
        return nullcontext()

    def execute(self, query):
        self.commands.append(query)
        assert query.startswith(("SET", "SELECT", "\n "))
        if "current_database" in query:
            self.row = self.name, datetime(2026,12,14,11,tzinfo=receipts.KST)
        elif "sha256" in query:
            self.row = self.digest,460,800,0
        elif "breadth" in query:
            raise PermissionError("internal detail")
        elif "atr_forward" in query:
            self.row = 1,date(2026,12,14)
        else:
            self.row = 0,None
        return self

    def fetchone(self):
        return self.row

def test_inventory_distinguishes_unavailable_zero_and_empty_candidate_set():
    db = Database()
    q=receipts.inventory(db)
    assert "READ ONLY" in db.commands[0] and len(q["lanes"])==7
    assert "internal detail" not in str(q)
    assert q["orders_enabled"] is q["signal_authorized"] is q["performance_verified"] is False
    lanes={x['key']:x for x in q["lanes"]}
    assert lanes["breadth"]["count"] is None and lanes["breadth"]["state"]=="UNAVAILABLE"
    assert lanes["paper"]["count"]==0 and lanes["paper"]["last"] is None
    assert lanes["atr"]["count"]==1 and lanes["atr"]["candidates"]==0
    assert lanes["atr"]["eligible"]==460 and lanes["atr"]["panel"]==800

def test_bad_digest_never_displays_candidates():
    q=receipts.inventory(Database(digest=False))["lanes"][0]
    assert q["state"]=="INVALID" and "candidates" not in q

def test_never_report_other_database_as_empty():
    with pytest.raises(ValueError,match="DATABASE"):
        receipts.inventory(Database("neondb"))

def test_anchor_skips_holidays_and_is_not_a_missed_run(monkeypatch):
    import nova_evolution_guarded_automation as a
    from nova_sre import research_diagnostic
    now=datetime(2026,12,14,8,41,tzinfo=receipts.KST)
    assert receipts.calendar_context(now.date())==dict(evolution_next="2026-12-18",rre_first_entry="2026-12-15",unified_first_entry="2026-12-15")
    assert receipts.calendar_context(date(2026,12,21))["evolution_next"]=="2026-12-28"
    monkeypatch.setattr(a,"preflight",lambda *x:{"source":{"anchor_session":False,"source_metadata_ready":True}})
    env=dict(NOVA_EVOLUTION_FORWARD_ENABLED="1",NOVA_ATR_SOURCE_READ_DSN="stub",NOVA_EVOLUTION_WRITER_DSN="stub")
    result=a.run("observe",env=env,now=now)
    assert result["state"]=="NOT_DUE_THIS_SESSION" and not result["db_write"]
    assert research_diagnostic(result,"observe",now)["action"]=="WAIT_FOR_NEXT_ANCHOR"


def test_breadth_uses_actual_open_and_counts_only_unobserved_sessions():
    d = date(2026, 12, 14)
    before = datetime(2026, 12, 14, 8, 45, tzinfo=receipts.KST)
    after = before.replace(hour=10)
    check = receipts.breadth_progress
    assert check(before, []) == dict(due=3, missing=3, next_day="2026-12-14")
    assert check(after, []) == dict(due=4, missing=4, next_day="2026-12-15")
    assert check(before, [d]) == dict(due=4, missing=3, next_day="2026-12-15")
    with pytest.raises(ValueError):
        check(after, [d, d])
    with pytest.raises(ValueError):
        check(after, [date(2026,12,15)])
    with pytest.raises(ValueError):
        check(after, [date(2026,12,13)])
