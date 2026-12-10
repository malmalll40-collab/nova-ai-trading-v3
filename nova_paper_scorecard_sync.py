"""Owner-requested read-only scorecard retrieval from the fixed GitHub workflow.

Disabled unless explicitly configured with a separate Actions read-only token.
No schedule, write, broker call, or user-supplied URL. Redirects are handled
without forwarding authorization. The artifact is not proof of investment results.
"""
import io
import json
import os
import zipfile
from datetime import datetime, timedelta, timezone
from threading import Thread
from urllib.parse import urlparse

import requests

REPO = "malmalll40-collab/nova-ai-trading-v3"
API = "https://api.github.com/repos/" + REPO
WORKFLOW = ".github/workflows/nova-evolution-guarded-research.yml"
NAME = "nova-evolution-scorecard"
FILE = "nova-evolution-report.json"
MAX_JSON = 262144
MAX_ZIP = 524288


def result(state, **fields):
    return dict(state=state, virtual_only=True, orders_enabled=False,
                independent_performance_verified=False, db_write=False, **fields)


def bounded(response, cap):
    if response.status_code != 200:
        raise ValueError("HTTP")
    chunks = bytearray()
    for chunk in response.iter_content(chunk_size=16384):
        chunks.extend(chunk)
        if len(chunks) > cap:
            raise ValueError("SIZE")
    return bytes(chunks)


def read_json(session, path, headers):
    with session.get(API+path, headers=headers, timeout=(3, 5), stream=True,
                     allow_redirects=False) as response:
        obj = json.loads(bounded(response, MAX_JSON))
    if not isinstance(obj, dict):
        raise ValueError("JSON")
    return obj


def positive_id(x):
    return type(x) is int and 0 < x < 10**15


def allowed_storage(url):
    if not isinstance(url, str) or len(url)>8192:
        return False
    try:
        p = urlparse(url)
        h = p.hostname or ""
        return (p.scheme=="https" and p.username is None and p.password is None
                and p.port in (None,443) and not p.fragment
                and (h.endswith(".blob.core.windows.net")
                     or h.endswith(".actions.githubusercontent.com")))
    except ValueError:
        return False


def unpack_document(raw, filename):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        items = z.infolist()
        if len(items)!=1 or items[0].filename!=filename or items[0].file_size>MAX_JSON or items[0].is_dir():
            raise ValueError("ZIP_SCOPE")
        with z.open(items[0]) as f:
            data=f.read(MAX_JSON+1)
    if len(data)>MAX_JSON:
        raise ValueError("SIZE")
    root=json.loads(data)
    if not isinstance(root,dict):
        raise ValueError("REPORT")
    return root


def unpack(raw):
    root=unpack_document(raw, FILE)
    report=root.get("paper_league")
    if not isinstance(report,dict) or any(report.get(k) is not v for k,v in {
        "virtual_only":True,"orders_enabled":False,"signal_authorized":False,
        "ranking_authorized":False,"independent_performance_verified":False,
        "db_write":False}.items()) or report.get("provider_calls")!=0:
        raise ValueError("REPORT_SCOPE")
    # Return only the existing compact scorecard, not other workflow data.
    return report


def actions_headers(env):
    token = env.get("NOVA_PAPER_SCORECARD_GITHUB_TOKEN", "")
    if not 20 <= len(token) <= 256 or any(c.isspace() for c in token) or token in (
            env.get("NOVA_ACCESS_TOKEN"), env.get("NOVA_PAPER_OWNER_TOKEN")):
        return None
    return {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}


def preflight(env=None, *, session_factory=None):
    """Read the fixed Actions artifact list once. No download or activation."""
    headers = actions_headers(os.environ if env is None else env)
    if headers is None:
        return result("SYNC_NOT_CONFIGURED")
    try:
        factory = session_factory or requests.Session
        with factory() as session:
            session.trust_env = False
            with session.get(API + "/actions/artifacts?name=" + NAME + "&per_page=1",
                             headers=headers, timeout=(3, 5), stream=True,
                             allow_redirects=False) as response:
                status = response.status_code
                if status in (401, 403, 429):
                    rate_limited = status == 429 or (status == 403 and
                        (response.headers.get("X-RateLimit-Remaining") == "0" or
                         "Retry-After" in response.headers))
                    state = "ACTIONS_RATE_LIMITED" if rate_limited else "ACTIONS_ACCESS_DENIED"
                    return result(state, http_status=status)
                if status != 200:
                    return result("ACTIONS_HTTP_ERROR", http_status=status)
                obj = json.loads(bounded(response, MAX_JSON))
        if not isinstance(obj, dict):
            return result("ACTIONS_RESPONSE_INVALID")
        total = obj.get("total_count")
        artifacts = obj.get("artifacts")
        if type(total) is not int or total < 0 or not isinstance(artifacts, list) or len(artifacts) > min(total, 1):
            return result("ACTIONS_RESPONSE_INVALID")
        return result("ACTIONS_READ_OK", http_status=200, artifact_count=total)
    except requests.Timeout:
        return result("ACTIONS_TIMEOUT")
    except requests.RequestException:
        return result("ACTIONS_NETWORK_ERROR")
    except (ValueError, TypeError):
        return result("ACTIONS_RESPONSE_INVALID")


def start_preflight_if_requested(env=None, *, now=None):
    env = os.environ if env is None else env
    now = datetime.now(timezone.utc) if now is None else now
    try:
        expires = datetime.fromisoformat(env.get("NOVA_PAPER_SCORECARD_PREFLIGHT_UNTIL", ""))
        remaining = expires - now
    except (TypeError, ValueError):
        return False
    if not timedelta(0) < remaining <= timedelta(minutes=15):
        return False

    def report():
        from ops_diagnostics import emit
        emit("paper_scorecard_preflight", preflight(env))

    Thread(target=report, daemon=True, name="nova-paper-scorecard-preflight").start()
    return True


def fetch(env=None, *, session_factory=None):
    return _fetch(NAME, unpack, 'paper_league', env, session_factory=session_factory)


REPORT_WORKFLOWS={
    NAME:(WORKFLOW,),
    "nova-paper-feedback":(WORKFLOW,),
    "nova-paper-challenger-registry":(WORKFLOW,),
    "nova-paper-exit-report":(WORKFLOW,".github/workflows/nova-paper-exit-research.yml"),
    "nova-paper-risk-variants":(WORKFLOW,".github/workflows/nova-paper-risk-variant-research.yml"),
}

def _fetch(name, decoder, field, env=None, *, session_factory=None, workflow=WORKFLOW):
    # The artifact name, not a caller-selected path, defines the exact allowed
    # workflows. Scheduled evening and dedicated manual reports share names.
    workflows=REPORT_WORKFLOWS.get(name,())
    if workflow not in workflows:
        raise ValueError('WORKFLOW_SCOPE')
    env=os.environ if env is None else env
    if env.get("NOVA_PAPER_SCORECARD_SYNC_ENABLED")!="1":
        return result("SYNC_DISABLED")
    headers = actions_headers(env)
    if headers is None:
        return result("SYNC_NOT_CONFIGURED")
    try:
        factory=session_factory or requests.Session
        with factory() as session:
            session.trust_env=False
            data=read_json(session,"/actions/artifacts?name="+name+"&per_page=10",headers)
            items=data.get("artifacts")
            if not isinstance(items,list) or len(items)>10:
                raise ValueError("ARTIFACTS")
            # Repository list is newest first; never claim that missing data is zero.
            for a in items:
                if not isinstance(a,dict) or a.get("name")!=name or a.get("expired") is not False:
                    continue
                run=a.get("workflow_run")
                aid=a.get("id")
                if (not isinstance(run,dict) or run.get("head_branch")!="main"
                    or not positive_id(run.get("id")) or not positive_id(aid)):
                    continue
                rid=run["id"]
                detail=read_json(session,"/actions/runs/"+str(rid),headers)
                if (detail.get("id")!=rid or detail.get("path") not in workflows
                    or detail.get("head_branch")!="main" or detail.get("status")!="completed"
                    or detail.get("conclusion")!="success"
                    or detail.get("event") not in ("schedule","workflow_dispatch")
                    or (detail.get("repository") or {}).get("full_name")!=REPO
                    or (detail.get("head_repository") or {}).get("full_name")!=REPO
                    or detail.get("head_sha")!=run.get("head_sha")):
                    continue
                if type(a.get("size_in_bytes")) is not int or not 0<a["size_in_bytes"]<=MAX_ZIP:
                    raise ValueError("ARTIFACT_SIZE")
                with session.get(API+"/actions/artifacts/"+str(aid)+"/zip",headers=headers,
                                 timeout=(3,5),stream=True,allow_redirects=False) as response:
                    if response.status_code!=302:
                        raise ValueError("REDIRECT")
                    location=response.headers.get("Location")
                if not allowed_storage(location):
                    raise ValueError("STORAGE")
                # A separate session avoids sending API cookies or authorization.
                with factory() as storage:
                    storage.trust_env=False
                    with storage.get(location,headers={"Accept":"application/zip"},
                                     timeout=(3,5),stream=True,allow_redirects=False) as response:
                        raw=bounded(response,MAX_ZIP)
                report=decoder(raw)
                return result("ARTIFACT_READY",workflow_run_id=rid,artifact_id=aid,**{field:report})
            return result("NO_RESEARCH_ARTIFACT")
    except Exception:
        return result("SYNC_UNAVAILABLE")
