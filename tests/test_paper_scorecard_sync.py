import io
import json
import zipfile
import nova_paper_scorecard_sync as s

TOKEN="test_token_"+"x"*30
ENV={"NOVA_PAPER_SCORECARD_SYNC_ENABLED":"1","NOVA_PAPER_SCORECARD_GITHUB_TOKEN":TOKEN}
URL="https://fixture.blob.core.windows.net/artifact?signature=fixture"
REPORT=dict(virtual_only=True,orders_enabled=False,signal_authorized=False,
            ranking_authorized=False,independent_performance_verified=False,
            db_write=False,provider_calls=0,state="NO_OBSERVATION_BATCHES")


def archive(report=REPORT,name=s.FILE):
    f=io.BytesIO()
    with zipfile.ZipFile(f,"w") as z:
        z.writestr(name,json.dumps({"paper_league":report,"unrelated":"not_returned"}))
    return f.getvalue()


class Response:
    def __init__(self,body=b"",status=200,headers=None):
        self.body=body
        self.status_code=status
        self.headers=headers or {}
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def iter_content(self,chunk_size):yield self.body


def fixture(*,location=URL,raw=None,workflow=s.WORKFLOW,expired=False):
    calls=[]
    art=dict(id=123,name=s.NAME,expired=expired,size_in_bytes=400,
             workflow_run=dict(id=456,head_branch="main",head_sha="a"*40))
    run=dict(id=456,path=workflow,head_branch="main",status="completed",
             conclusion="success",event="schedule",head_sha="a"*40,
             repository=dict(full_name=s.REPO),head_repository=dict(full_name=s.REPO))
    class Session:
        def __enter__(self):return self
        def __exit__(self,*args):return False
        def get(self,url,**kw):
            calls.append((url,kw))
            assert kw["allow_redirects"] is False and kw["stream"] is True
            if url.startswith(s.API+"/actions/artifacts?"):
                return Response(json.dumps(dict(artifacts=[art])).encode())
            if url==s.API+"/actions/runs/456":
                return Response(json.dumps(run).encode())
            if url==s.API+"/actions/artifacts/123/zip":
                return Response(status=302,headers={"Location":location})
            if url==URL:
                return Response(raw if raw is not None else archive())
            raise AssertionError("unexpected URL")
    return calls,Session


def test_scorecard_sync_disabled_and_reused_token_never_connect():
    def forbidden():raise AssertionError("network")
    assert s.fetch({},session_factory=forbidden)["state"]=="SYNC_DISABLED"
    assert s.fetch(dict(ENV,NOVA_PAPER_OWNER_TOKEN=TOKEN),session_factory=forbidden)["state"]=="SYNC_NOT_CONFIGURED"


def test_scorecard_sync_correct_scope_and_no_token_forwarding():
    calls,factory=fixture()
    got=s.fetch(ENV,session_factory=factory)
    assert got["state"]=="ARTIFACT_READY" and got["paper_league"]==REPORT
    assert got["workflow_run_id"]==456 and got["artifact_id"]==123
    assert len(calls)==4 and all(c[1]["headers"]["Authorization"]=="Bearer "+TOKEN for c in calls[:3])
    assert "Authorization" not in calls[-1][1]["headers"]
    assert TOKEN not in str(got) and "unrelated" not in str(got)


def test_scorecard_sync_wrong_workflow_and_expired_artifacts():
    for kw in (dict(workflow=".github/workflows/other.yml"),dict(expired=True)):
        calls,factory=fixture(**kw)
        assert s.fetch(ENV,session_factory=factory)["state"]=="NO_RESEARCH_ARTIFACT"
        assert all(c[0]!=URL for c in calls)


def test_scorecard_sync_blocks_redirect_and_unsafe_zip():
    for kw in (dict(location="http://127.0.0.1/"),dict(location="https://evil.example/"),
               dict(raw=archive(name="../"+s.FILE)),dict(raw=archive(dict(REPORT,orders_enabled=True))),
               dict(raw=b"x"*(s.MAX_ZIP+1))):
        calls,factory=fixture(**kw)
        got=s.fetch(ENV,session_factory=factory)
        assert got["state"]=="SYNC_UNAVAILABLE" and TOKEN not in str(got)
        assert "paper_league" not in got


def test_scorecard_sync_invalid_storage_hosts():
    for url in ("https://fixture.blob.core.windows.net.evil.example/a",
                "https://user@fixture.blob.core.windows.net/a",
                "https://fixture.blob.core.windows.net:123/a","https://127.0.0.1/a"):
        assert not s.allowed_storage(url)
    assert s.allowed_storage(URL)


def test_preflight_verifies_actions_with_disabled_sync_and_no_artifacts():
    seen = []

    class ReadSession:
        trust_env = True

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, **kwargs):
            assert not self.trust_env
            assert url == s.API + "/actions/artifacts?name=" + s.NAME + "&per_page=1"
            assert kwargs["headers"]["Authorization"] == "Bearer " + TOKEN
            assert not kwargs["allow_redirects"]
            seen.append(url)
            return Response(json.dumps({"total_count": 0, "artifacts": []}).encode())

    report = s.preflight({"NOVA_PAPER_SCORECARD_GITHUB_TOKEN": TOKEN}, session_factory=ReadSession)
    assert report["state"] == "ACTIONS_READ_OK"
    assert report["http_status"] == 200 and report["artifact_count"] == 0
    assert report["orders_enabled"] is False and len(seen) == 1


def test_startup_preflight_does_not_run_outside_short_explicit_window(monkeypatch):
    from datetime import datetime, timezone

    now = datetime(2026, 12, 10, 1, 0, tzinfo=timezone.utc)
    started = []

    class FakeThread:
        def __init__(self, **kwargs):
            assert kwargs["daemon"]
            self.name = kwargs["name"]

        def start(self):
            started.append(self.name)

    monkeypatch.setattr(s, "Thread", FakeThread)
    assert s.start_preflight_if_requested({}, now=now) is False
    for expiry in ("2026-12-10T01:00:00Z", "2026-12-10T01:16:00Z", "2026-12-10T01:05:00"):
        assert s.start_preflight_if_requested({"NOVA_PAPER_SCORECARD_PREFLIGHT_UNTIL": expiry}, now=now) is False
    assert s.start_preflight_if_requested({"NOVA_PAPER_SCORECARD_PREFLIGHT_UNTIL": "2026-12-10T01:05:00Z"}, now=now)
    assert started == ["nova-paper-scorecard-preflight"]
