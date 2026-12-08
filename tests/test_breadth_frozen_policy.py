from pathlib import Path
import pytest
import nova_breadth_frozen_policy as m

def test_frozen_source_blobs_match_checkout_and_reject_changes(tmp_path,monkeypatch):
    assert m.check_sources()==m.FILES
    path=tmp_path/'engine.py'
    path.write_bytes(b'original')
    monkeypatch.setattr(m,'FILES',{'engine.py':m.git_blob(b'original')})
    assert m.check_sources(tmp_path)==m.FILES
    path.write_bytes(b'modified')
    with pytest.raises(ValueError,match='FROZEN_SOURCE_MISMATCH:engine.py'):m.check_sources(tmp_path)

def test_runtime_mismatch_fails_closed(monkeypatch):
    monkeypatch.setattr(m.platform,'python_version',lambda:m.PYTHON)
    monkeypatch.setattr(m,'version',lambda name:m.PACKAGES[name])
    assert m.check_runtime()['packages']==m.PACKAGES
    monkeypatch.setattr(m,'version',lambda name:'wrong' if name=='numpy' else m.PACKAGES[name])
    with pytest.raises(ValueError,match='FROZEN_PACKAGE_MISMATCH:numpy'):m.check_runtime()
    monkeypatch.setattr(m.platform,'python_version',lambda:'wrong')
    with pytest.raises(ValueError,match='FROZEN_PYTHON_MISMATCH'):m.check_runtime()

def test_seed_fixed_actual_digest_and_manifest(monkeypatch):
    monkeypatch.setattr(m,'check_runtime',lambda:dict(python=m.PYTHON,packages=m.PACKAGES))
    a=m.verify()
    assert a==m.verify() and not a['prospective_qualified'] and not a['signal_authorized']
    q=dict(asof='20261204',sessions=650,symbols=60,archive_integrity_verified=True,input_sha256=m.SEED_INPUT_SHA,panel_sha256=m.PANEL_SHA)
    assert m.verify_seed(q)
    with pytest.raises(ValueError,match='FROZEN_SEED_MISMATCH'):m.verify_seed(dict(q,input_sha256='0'*64))
