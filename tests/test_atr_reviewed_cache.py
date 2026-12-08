from datetime import date
import pytest
import nova_atr_reviewed_calendar as cal
import nova_atr_history_cache as c

def test_only_exact_reviewed_closures(monkeypatch):
    days=tuple(date(2026,m,d) for m,d in [(6,2),(6,3),(6,4),(7,16),(7,17),(7,20)])
    monkeypatch.setattr(cal,'get_krx_session_dates',lambda s,e:days)
    assert cal.reviewed_sessions(days[0],days[-1])==tuple(x for x in days if x not in cal.CLOSED)
def test_private_cache_permission(tmp_path):
    tmp_path.chmod(0o755)
    with pytest.raises(ValueError,match='PRIVATE_CACHE_REQUIRED'):c.private_dir(tmp_path)
    tmp_path.chmod(0o700)
    assert c.private_dir(tmp_path)==tmp_path
def test_cache_inventory_and_symlink(tmp_path,monkeypatch):
    tmp_path.chmod(0o700);monkeypatch.setattr(c.h,'MEMBERS',{'a.csv'})
    with pytest.raises(ValueError,match='CACHE_INVENTORY'):c.checked_files(tmp_path)
    target=tmp_path.parent/'target';target.write_text('test')
    (tmp_path/'a.csv').symlink_to(target)
    with pytest.raises(ValueError,match='PRIVATE_MEMBER_REQUIRED'):c.checked_files(tmp_path)
    (tmp_path/'a.csv').unlink();(tmp_path/'a.csv').write_text('test');(tmp_path/'a.csv').chmod(0o600)
    assert c.checked_files(tmp_path)==tmp_path
