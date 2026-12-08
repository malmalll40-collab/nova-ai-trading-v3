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


def test_connect_diagnostics_missing_password_and_auth_failure(monkeypatch):
    import psycopg
    with pytest.raises(ValueError,match='WRITER_PASSWORD_MISSING'):
        m.connect_checked('postgresql://writer@localhost/db','WRITER')
    def fail(*a,**k):raise psycopg.OperationalError('password authentication failed for private user')
    monkeypatch.setattr(psycopg,'connect',fail)
    with pytest.raises(ValueError,match='WRITER_AUTH_FAILED') as exc:
        m.connect_checked('postgresql://writer:dummy@localhost/db','WRITER')
    assert m.safe_error(exc.value)['reason']=='WRITER_AUTH_FAILED'


def test_scope_diagnostics_are_field_only():
    good='postgresql://nova_breadth_writer:dummy@unit.neon.tech/nova_research?sslmode=require'
    m.check_writer_options(good)
    for bad,code in ((good.replace('/nova_research','/neondb'),'DATABASE'),
                     (good.replace('nova_breadth_writer','wrong'),'ROLE'),
                     (good.replace('unit.neon.tech','localhost'),'HOST'),
                     (good.replace('sslmode=require','sslmode=disable'),'TLS'),
                     (good+'&options=-c%20search_path%3Dpublic','EXTRA_OPTIONS')):
        with pytest.raises(ValueError) as exc:m.check_writer_options(bad)
        q=m.safe_error(exc.value)
        assert q['reason']=='WRITER_DSN_SCOPE_'+code and 'dummy' not in str(q)
