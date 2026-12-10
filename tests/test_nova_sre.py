import json
from datetime import datetime
from zoneinfo import ZoneInfo
from nova_sre import stage_failure,research_diagnostic

NOW=datetime(2026,12,11,4,45,tzinfo=ZoneInfo("Asia/Seoul"))

def test_existing_claim_is_never_released_or_retried():
    q=stage_failure(ValueError("PREEXISTING_CLAIM"),"TARGET_APPEND")
    assert q["code"]=="PREEXISTING_CLAIM" and q["action"]=="PRESERVE_CLAIM_REVIEW_TERMINAL_EVIDENCE"
    assert not q["automatic_retry"] and not q["claim_release"]

def test_diagnostics_never_export_arbitrary_exception_text():
    q=stage_failure(ValueError("postgresql://private-secret"),"SOURCE_READ")
    assert q["code"]=="UNCLASSIFIED" and "private-secret" not in json.dumps(q)

def test_known_database_errors_are_classified_without_sql_text():
    class E(Exception):sqlstate="42501"
    q=stage_failure(E("private SQL"),"TARGET_APPEND")
    assert q["code"]=="PRIVILEGE" and "private SQL" not in json.dumps(q)

def test_late_observation_cannot_be_backfilled():
    q=research_diagnostic({"state":"OUTSIDE_OBSERVATION_WINDOW"},"observe",NOW)
    assert q["action"]=="PRESERVE_MISSED_WINDOW_NO_BACKFILL" and not q["automatic_retry"]

def test_missing_source_and_empty_batches_are_distinct():
    assert research_diagnostic({"state":"SOURCE_NOT_READY"},"outcomes",NOW)["action"]=="VERIFY_PUBLISHED_ARCHIVE_AND_ANCHOR"
    assert research_diagnostic({"state":"NO_OBSERVATION_BATCHES"},"outcomes",NOW)["action"]=="WAIT_FOR_VALID_PROSPECTIVE_OBSERVATION"

def test_unknown_states_and_existing_batches_fail_closed():
    q=research_diagnostic({"state":"EXISTING_LANE_HOLD"},"observe_after_archive",NOW)
    assert q["action"]=="VERIFY_EXISTING_BATCH_NO_RETRY"
    q=research_diagnostic({"state":"private text"},"unknown",NOW)
    assert "private text" not in json.dumps(q) and q["mode"]=="UNKNOWN" and not q["claim_release"]
