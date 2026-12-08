import pytest
import nova_breadth_activation_preflight as m

def test_missing_credentials_fail_closed():
    for a,b in ((None,None),('source',None),(None,'writer')):
        with pytest.raises(ValueError,match='NOT_CONFIGURED'):m.run(a,b)

def test_preflight_rejects_wrong_writer_dsn(monkeypatch):
    monkeypatch.setattr(m.source,'options',lambda d:None)
    with pytest.raises(ValueError,match='WRITER_DSN_SCOPE'):
        m.run('source','postgresql://unrelated:dummy@localhost/nova_research')


def test_preflight_safe_error_never_exposes_unknown_details():
    assert m.safe_error(ValueError('WRITER_DSN_SCOPE'))['reason']=='WRITER_DSN_SCOPE'
    q=m.safe_error(ValueError('postgresql://private:secret@example.invalid/db'))
    assert q['reason']=='DETAIL_WITHHELD' and 'secret' not in str(q)
