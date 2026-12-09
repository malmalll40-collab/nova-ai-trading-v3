import nova_paper_cloud_preflight as p


def env():
    return {
        "NOVA_PAPER_CLOUD_ENABLED": "0",
        "NOVA_PAPER_OWNER_TOKEN": "x" * 48,
        "NOVA_ACCESS_TOKEN": "y" * 48,
        "NOVA_PAPER_OWNER_ACCOUNT_ID": "12345678-1234-4234-8234-123456789abc",
        "NOVA_PAPER_CLOUD_DSN": "postgresql://nova_paper_writer:sentinel@localhost/nova_paper?sslmode=require",
    }


class DB:
    def __init__(self, permitted=True):
        self.permitted = permitted
        self.queries = []
        self.last = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql):
        self.queries.append(sql)
        self.last = sql
        return self

    def fetchone(self):
        assert self.last == p.PERMISSIONS
        return (self.permitted,)

    def fetchall(self):
        assert self.last.startswith("SELECT 1 FROM")
        return []


def test_paper_preflight_missing_and_enabled_never_connect():
    def blocked(*args, **kwargs):
        raise AssertionError("must not connect")
    assert p.run({}, connect=blocked)["state"] == "CONFIG_MISSING"
    e = env()
    e["NOVA_PAPER_CLOUD_ENABLED"] = "1"
    assert p.run(e, connect=blocked)["state"] == "DISABLE_BEFORE_PREFLIGHT"


def test_paper_preflight_rejects_reused_and_wrong_scope():
    e = env()
    e["NOVA_PAPER_OWNER_TOKEN"] = e["NOVA_ACCESS_TOKEN"]
    assert p.run(e)["state"] == "CONFIG_REUSED_TOKEN"
    for dsn in [
        "postgresql://owner:sentinel@localhost/nova_paper?sslmode=require",
        "postgresql://nova_paper_writer:sentinel@localhost/neondb?sslmode=require",
        "postgresql://nova_paper_writer@localhost/nova_paper?sslmode=require",
        "postgresql://nova_paper_writer:sentinel@localhost/nova_paper?sslmode=disable",
    ]:
        e = env()
        e["NOVA_PAPER_CLOUD_DSN"] = dsn
        assert p.run(e)["state"] == "CONFIG_INVALID"


def test_paper_preflight_read_only_ready_and_no_activation():
    db = DB()
    got = p.run(env(), connect=lambda *a, **kw: db)
    assert got["state"] == "READ_ONLY_READY"
    assert got["db_write"] is False and got["activation_authorized"] is False
    assert got["orders_enabled"] is False and got["provider_calls"] == 0
    assert db.queries[0] == "SET TRANSACTION READ ONLY"
    assert len(db.queries) == 5
    assert "sentinel" not in str(got)


def test_paper_preflight_permission_failure_and_sanitized_db_error():
    db = DB(False)
    assert p.run(env(), connect=lambda *a, **kw: db)["state"] == "WRITER_SCOPE_BLOCKED"
    assert len(db.queries) == 3
    def fail(*args, **kwargs):
        raise RuntimeError("sentinel")
    got = p.run(env(), connect=fail)
    assert got["state"] == "DATABASE_UNAVAILABLE"
    assert "sentinel" not in str(got)


def test_runtime_preflight_unconfigured_skips():
    assert p.runtime_probe({}) is None


def test_runtime_preflight_enabled_is_read_only_and_does_not_change_environment():
    e = env()
    e["NOVA_PAPER_CLOUD_ENABLED"] = "1"
    before = dict(e)
    db = DB()
    got = p.runtime_probe(e, connect=lambda *a, **kw: db)
    assert got["state"] == "READ_ONLY_READY" and got["enabled_requested"] is True
    assert got["activation_authorized"] is False and got["http_auth_verified"] is False
    assert got["db_write"] is False and db.queries[0] == "SET TRANSACTION READ ONLY"
    assert e == before and "sentinel" not in str(got)


def test_runtime_preflight_disabled_preserves_disabled_state():
    e = env()
    got = p.runtime_probe(e, connect=lambda *a, **kw: DB())
    assert got["state"] == "READ_ONLY_READY" and got["enabled_requested"] is False
    assert e["NOVA_PAPER_CLOUD_ENABLED"] == "0"


def test_runtime_preflight_bad_flag_and_missing_credentials_block():
    e = env()
    e["NOVA_PAPER_CLOUD_ENABLED"] = "invalid"
    def forbidden(*a, **kw):
        raise AssertionError("unexpected DB connection")
    assert p.runtime_probe(e, connect=forbidden)["state"] == "INVALID_ENABLE_FLAG"
    assert p.runtime_probe({"NOVA_PAPER_CLOUD_ENABLED": "1"}, connect=forbidden)["state"] == "CONFIG_MISSING"
