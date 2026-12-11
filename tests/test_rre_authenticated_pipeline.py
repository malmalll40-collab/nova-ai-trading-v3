import pytest
import nova_rre_authenticated_pipeline as m
def env():
    return dict(NOVA_RRE_COMMITMENT_KEY="ab"*32,NOVA_RRE_COMMITMENT_WRITER_DSN="dummy",
        NOVA_ATR_SOURCE_READ_DSN="source",GH_TOKEN="dummy",NOVA_RRE_VERIFIED_ARCHIVE_ENABLED="1")
def test_unconfigured_no_connection():
    q=m.readiness({},connect=lambda x:pytest.fail("no credentials"))
    assert q["state"]=="AUTH_CONFIGURATION_INCOMPLETE" and q["db_write"] is False
def test_key_format_invalid():
    with pytest.raises(Exception):m.readiness({"NOVA_RRE_COMMITMENT_KEY":"bad"})
def test_auth_ready_readonly(monkeypatch):
    monkeypatch.setattr(m,"writer_preflight",lambda db:0)
    q=m.readiness(env())
    assert q["state"]=="AUTH_CONFIGURATION_READY" and q["writer_authenticated"] and q["db_write"] is False
def test_archive_disabled_never_reads():
    e=env();e["NOVA_RRE_VERIFIED_ARCHIVE_ENABLED"]="0"
    with pytest.raises(Exception):m.verify_archive(e,1,check=lambda *a,**k:pytest.fail("disabled"))
def test_archive_requires_reproduction(monkeypatch):
    monkeypatch.setattr(m,"writer_preflight",lambda db:0)
    r={"decision_day":"20261214"};meta={"artifact_id":2}
    with pytest.raises(Exception):m.verify_archive(env(),1,verify=lambda *a:(r,meta),
        reproduce=lambda *a:{"state":"NOT_VERIFIED"},store=lambda *a:pytest.fail("must not store"))
def test_archive_after_verified_reproduction(monkeypatch):
    monkeypatch.setattr(m,"writer_preflight",lambda db:0)
    r={"decision_day":"20261214"};meta={"artifact_id":2};calls=[]
    def replay(*a):
        calls.append("replay")
        return dict(state="COMMITMENT_HMAC_REPRODUCED",hmac_content_verified=True,github_api_artifact_provenance_checked=True,run_id=1,artifact_id=2,decision_day=r["decision_day"])
    def store(db,receipt,metadata):
        calls.append("store");assert receipt==r and metadata==meta
        return dict(state="ENVELOPE_INSERT_READBACK",decision_day=r["decision_day"])
    q=m.verify_archive(env(),1,verify=lambda *a:(r,meta),reproduce=replay,store=store)
    assert calls==["replay","store"] and q["db_write"] and not q["signal_authorized"]
