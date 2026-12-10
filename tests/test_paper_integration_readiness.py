import nova_paper_integration_readiness as m

ENV={"NOVA_ATR_SOURCE_READ_DSN":"fixture-source","NOVA_EVOLUTION_WRITER_DSN":"fixture-writer"}
def good(*args):
    return dict(state="EVOLUTION_CONNECTION_PREFLIGHT_METADATA_ONLY",orders_enabled=False,
        source=dict(source_metadata_ready=True,missing_days=[],latest_published="2026-12-10",
                    latest_stored="20261210",first_anchor_reached=True,observation_window_ready=True),
        writer_batch_count=0,writer_capacity_ready=True)
def ready(*args):
    return dict(state="READ_ONLY_READY",db_write=False,orders_enabled=False,provider_calls=0)

def test_missing_configuration_reports_hold_without_connection():
    def forbidden(*a):raise AssertionError("must not connect")
    q=m.run({},evolution=forbidden)
    assert q["checks"]["evolution"]["state"]=="CONFIG_MISSING"
    assert q["state"]=="INTEGRATION_HOLD" and q["db_write"] is False

def test_all_preflights_ready_never_authorize_execution():
    q=m.run(dict(ENV,**{k:"1" for k in m.FLAGS}),evolution=good,depth=ready,registry=ready)
    assert q["checks"]["evolution"]["source_ready"] is True
    assert q["state"]=="INTEGRATION_HOLD" and q["auto_apply"] is False
    assert q["live_feed_verified"] is False and q["orders_enabled"] is False
    assert "LIVE_DEPTH_FEED_NOT_VERIFIED" in q["blockers"]

def test_missing_archive_and_disabled_flags_reported():
    def incomplete(*a):
        q=good()
        q["source"].update(source_metadata_ready=False,missing_days=["20261209"],first_anchor_reached=False)
        return q
    q=m.run(ENV,evolution=incomplete,depth=ready,registry=ready)
    assert q["checks"]["evolution"]["missing_days"]==["20261209"]
    assert "OFFICIAL_SOURCE_NOT_READY_OR_UNVERIFIED" in q["blockers"]
    assert "REGISTRY_AUTOMATION_NOT_ENABLED" in q["blockers"]

def test_invalid_scope_and_exceptions_are_sanitized():
    def failure(*a):raise ValueError("fixture credential")
    def wrong(*a):return dict(ready(),db_write=True)
    q=m.run(ENV,evolution=failure,depth=wrong,registry=ready)
    assert q["checks"]["evolution"]=={"state":"CHECK_BLOCKED"}
    assert q["checks"]["depth"]=={"state":"CHECK_BLOCKED"}
    assert "fixture" not in str(q)

def test_existing_enabled_preflight_refusal_respected():
    def disabled(*a):return dict(ready(),state="DISABLE_BEFORE_PREFLIGHT")
    q=m.run(dict(ENV,NOVA_PAPER_CHALLENGER_REGISTRY_ENABLED="1"),evolution=good,depth=ready,registry=disabled)
    assert q["configured_flags"]["NOVA_PAPER_CHALLENGER_REGISTRY_ENABLED"]=="ENABLED"
    assert "REGISTRY_CONNECTION_NOT_VERIFIED" in q["blockers"]
