import pytest
import nova_atr_down_runner as m

ENV=dict(NOVA_ATR_DOWN_FORWARD_ENABLED="1",NOVA_ATR_SOURCE_READ_DSN="source",NOVA_ATR_WRITER_DSN="writer")

def test_disabled_and_explicit_apply(monkeypatch):
    monkeypatch.setattr(m.observe,"prepare",lambda *a,**k:pytest.fail("unexpected read"))
    assert m.run("observe",apply=True,env={})["state"]=="DISABLED"
    with pytest.raises(ValueError,match="MODE"):m.run("observe",env=ENV)
    with pytest.raises(ValueError,match="MODE"):m.run("preview",apply=True,env=ENV)

def test_preflight_without_activation(monkeypatch):
    monkeypatch.setattr(m,"preflight",lambda s,w:{"state":"PREFLIGHT","source":s,"writer":w})
    env=dict(ENV,NOVA_ATR_DOWN_FORWARD_ENABLED="0")
    assert m.run("preflight",env=env)["state"]=="PREFLIGHT"
    with pytest.raises(ValueError,match="CONFIGURATION"):m.run("preflight",env={})

def test_observation_blocks_missing_archive(monkeypatch):
    monkeypatch.setattr(m,"preflight",lambda *a:{"source":{"source_metadata_ready":False,"first_anchor_reached":True}})
    monkeypatch.setattr(m.observe,"prepare",lambda *a,**k:pytest.fail("unexpected observation"))
    monkeypatch.setattr(m.store,"persist",lambda *a:pytest.fail("unexpected write"))
    with pytest.raises(ValueError,match="SOURCE_NOT_READY"):m.run("observe",apply=True,env=ENV)

def test_preview_and_explicit_observation_paths(monkeypatch):
    q=dict(asof="2026-12-10",reports={"KOSPI":{"rows":[{}],"eligible_history_count":1}})
    monkeypatch.setattr(m.observe,"prepare",lambda *a,**k:q)
    calls=[]
    monkeypatch.setattr(m.store,"persist",lambda w,r:(calls.append((w,r)) or {"state":"STORED"}))
    monkeypatch.setattr(m,"preflight",lambda *a:{"source":{"source_metadata_ready":True,"first_anchor_reached":True}})
    assert m.run("preview",env=ENV)["candidate_count"]==1
    assert calls==[]
    assert m.run("observe",apply=True,env=ENV)["state"]=="STORED"
    assert calls==[("writer",q)]
