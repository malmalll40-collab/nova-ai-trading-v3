"""Opt-in RRE recovery from the existing independent evolution wakeup.

Preserve original capture, artifact provenance, HMAC and append-only writer.
No new clock, provider call or production signal. No retry on ambiguous POST.
"""
import json
import os
import time as delay
from datetime import datetime, time, timedelta
import requests
from krx_publication import KST, local
from nova_paper_cloud_ledger import require
import nova_rre_preopen_commitment as capture
import nova_rre_artifact_provenance as provenance
import nova_rre_authenticated_pipeline as pipeline
import nova_rre_commitment_store as ledger

PRIMARY = "nova-rre-scheduled-capture.yml"
MANUAL = "nova-rre-preopen-commitment.yml"
HANDOFF = "nova-rre-morning-handoff.yml"
UPSTREAM = ".github/workflows/nova-evolution-guarded-research.yml"
UPSTREAM_BLOB = "d2b20e1e8e9ddd579120db1dcb8487c97e96b445"
LEGACY_UPSTREAM_BLOB = "220ab9b803b015bc52afb2100c0cae25cb7597ed"
FLAG = "NOVA_RRE_MORNING_HANDOFF_ENABLED"
SAFE = dict(signal_authorized=False, ranking_authorized=False,
            orders_enabled=False, provider_calls=0, independent_holdout=False)


def gate(now, upstream, scope_for=capture.scope):
    now = local(now)
    expected = scope_for(now)
    if expected is None or not time(8, 41) <= now.time() < time(8, 46):
        return None
    require(upstream["path"] == UPSTREAM and upstream["event"] == "workflow_dispatch"
            and upstream["head_branch"] == "main" and upstream["run_attempt"] == 1
            and upstream["status"] == "completed" and upstream["conclusion"] == "success"
            and upstream["repository"]["id"] == upstream["head_repository"]["id"] == provenance.REPO_ID,
            "UPSTREAM_ORIGIN")
    started = local(provenance.utc(upstream["created_at"]))
    ended = local(provenance.utc(upstream["updated_at"]))
    if started.date() != now.date() or not time(8, 41) <= started.time() < time(8, 43):
        return None
    if not started <= ended <= now or now - ended > timedelta(minutes=3):
        return None
    return expected


def inventory(client, workflow, now):
    start = local(now).replace(hour=0, minute=0, second=0, microsecond=0)
    path = "/actions/workflows/" + workflow + "/runs"
    data = client.get(path + "?branch=main&per_page=100&created=%3E%3D" +
                      start.astimezone(provenance.utc("2000-01-01T00:00:00Z").tzinfo).isoformat().replace("+00:00", "Z"))
    rows = data["workflow_runs"]
    require(isinstance(rows, list) and len(rows) == data["total_count"] and len(rows) < 100,
            "RUN_INVENTORY")
    for r in rows:
        require(r["head_branch"] == "main" and
                r["head_repository"]["id"] == provenance.REPO_ID and
                r["path"] == ".github/workflows/" + workflow and
                local(provenance.utc(r["created_at"])).date() == start.date(),
                "RUN_ORIGIN")
    # Include older active jobs that might still hold the shared capture lock.
    for status in ("queued", "in_progress", "waiting", "requested", "pending"):
        q = client.get(path + "?branch=main&status=" + status + "&per_page=1")
        require(type(q["total_count"]) is int and q["total_count"] >= 0, "ACTIVE_INVENTORY")
        if q["total_count"]:
            return rows, True
    return rows, any(r["status"] != "completed" for r in rows)


def skipped_before_window(row, today):
    # GitHub also creates workflow_run records when the job's if: is false.
    # Ignore only a first-attempt skip conclusively finished before the window.
    if (row.get("status") != "completed" or row.get("conclusion") != "skipped"
            or row.get("run_attempt") != 1 or not row.get("updated_at")):
        return False
    created = local(provenance.utc(row["created_at"]))
    ended = local(provenance.utc(row["updated_at"]))
    return created.date() == ended.date() == today and created <= ended and ended.time() < time(8, 41)


def has_artifact(client, run_id):
    q = client.get("/actions/runs/" + str(run_id) + "/artifacts?per_page=100")
    require(q["total_count"] == len(q["artifacts"]) < 100, "ARTIFACT_INVENTORY")
    return bool(q["artifacts"])


def primary_hold(client, now):
    rows, active = inventory(client, PRIMARY, now)
    return active or any(has_artifact(client, r["id"]) for r in rows)


def existing_day(env, day):
    dsn = env["NOVA_RRE_COMMITMENT_WRITER_DSN"]
    rows = ledger.read(lambda: pipeline.connect_default(dsn))
    return any(r["receipt"]["decision_day"] == day for r in rows)


def dispatch(token):
    # One request, no redirects or transport retries.
    url = "https://api.github.com/repos/" + provenance.REPO + "/actions/workflows/" + MANUAL + "/dispatches"
    with requests.post(url, headers={"Authorization": "Bearer " + token,
                       "Accept": "application/vnd.github+json",
                       "X-GitHub-Api-Version": "2022-11-28"},
                       json={"ref": "main", "inputs": {"mode": "capture"}},
                       timeout=(5, 10), allow_redirects=False) as r:
        require(r.status_code in (200, 204), "DISPATCH_UNCONFIRMED")


def run(env, *, clock=lambda: datetime.now(KST), client_factory=provenance.GitHub,
        readiness=pipeline.readiness, stored=existing_day, send=dispatch,
        archive=pipeline.verify_archive, sleep=delay.sleep, scope_for=capture.scope):
    require(env.get("GITHUB_REPOSITORY") == provenance.REPO and
            env.get("GITHUB_REF") == "refs/heads/main" and env.get("GITHUB_RUN_ATTEMPT") == "1",
            "TRUSTED_MAIN")
    def report(state, **kw):
        return dict(state=state, **SAFE, **kw)
    if env.get("GITHUB_EVENT_NAME") == "push":
        q = readiness(env)
        require(q["state"] == "AUTH_CONFIGURATION_READY", "AUTH_NOT_READY")
        return report("HANDOFF_PREFLIGHT", readiness=q, db_write=False)
    require(env.get("GITHUB_EVENT_NAME") == "workflow_run", "EVENT")
    if env.get(FLAG) != "1" or env.get("NOVA_RRE_AUTOMATION_PAUSED") == "1":
        return report("HANDOFF_DISABLED", db_write=False)
    client = client_factory(env.get("GH_TOKEN"))
    upstream_id = int(env["UPSTREAM_RUN_ID"])
    require(ledger.posint(upstream_id), "UPSTREAM_ID")
    upstream = client.get("/actions/runs/" + str(upstream_id))
    require(upstream["id"] == upstream_id, "UPSTREAM_ID")
    expected = gate(clock(), upstream, scope_for)
    if expected is None:
        return report("OUTSIDE_HANDOFF_WINDOW", db_write=False)
    # Exact already-reviewed independent evolution receiver at upstream HEAD.
    f = client.get("/contents/" + UPSTREAM + "?ref=" + upstream["head_sha"])
    require(f["type"] == "file" and f["path"] == UPSTREAM and f["sha"] in (UPSTREAM_BLOB, LEGACY_UPSTREAM_BLOB), "UPSTREAM_PIN")
    q = readiness(env)
    require(q["state"] == "AUTH_CONFIGURATION_READY", "AUTH_NOT_READY")
    day = expected[0]
    if stored(env, day):
        return report("EXISTING_RECEIPT_HOLD", db_write=False)
    if primary_hold(client, clock()):
        return report("PRIMARY_ACTIVE_OR_ARTIFACT_HOLD", db_write=False)
    manual, active = inventory(client, MANUAL, clock())
    if active or manual:
        return report("MANUAL_CAPTURE_ALREADY_ATTEMPTED", db_write=False)
    # Prevent any repeated handoff even after an ambiguous POST.
    handoff, _ = inventory(client, HANDOFF, clock())
    run_id = int(env["GITHUB_RUN_ID"])
    current = [r for r in handoff if r["id"] == run_id]
    require(len(current) == 1, "SELF_INVENTORY")
    created = provenance.utc(current[0]["created_at"])
    if any(r["id"] != run_id and r["event"] == "workflow_run" and
           provenance.utc(r["created_at"]) <= created and
           not skipped_before_window(r, local(created).date())
           for r in handoff):
        return report("EARLIER_HANDOFF_HOLD", db_write=False)
    now = clock()
    if gate(now, upstream, scope_for) != expected:
        return report("HANDOFF_DEADLINE_PASSED", db_write=False)
    send(env.get("GH_TOKEN"))
    # Never retry a dispatch. Accept only a unique new manual capture run.
    for _ in range(75):
        rows, _active = inventory(client, MANUAL, clock())
        if len(rows) > 1:
            return report("AMBIGUOUS_MANUAL_RUN", db_write=False)
        if len(rows) == 1:
            r = rows[0]
            require(r["event"] == "workflow_dispatch" and r["run_attempt"] == 1 and
                    provenance.utc(r["created_at"]) >= now - timedelta(seconds=2), "MANUAL_ORIGIN")
            if r["status"] == "completed":
                if r["conclusion"] != "success" or not has_artifact(client, r["id"]):
                    return report("CAPTURE_NOT_CONFIRMED", db_write=False)
                # The existing authenticated verifier enforces authentic artifact
                # provenance, exact source/HMAC and the original pre-open scope.
                if stored(env, day) or primary_hold(client, clock()):
                    return report("PRIMARY_OR_RECEIPT_HOLD_AFTER_CAPTURE", db_write=False)
                # Verify the artifact belongs to the requested entry day BEFORE writing.
                receipt, meta = provenance.verify(client, r["id"])
                require((receipt["decision_day"], receipt["entry_day"], receipt["opening_kst"]) == expected,
                        "HANDOFF_CAPTURE_SCOPE")
                result = archive(dict(env, NOVA_RRE_VERIFIED_ARCHIVE_ENABLED="1"), r["id"])
                require(result["state"] == "VERIFIED_ENVELOPE_READBACK" and result["decision_day"] == day,
                        "HANDOFF_READBACK")
                return report("HANDOFF_VERIFIED_READBACK", archive=result, db_write=result["db_write"])
        if local(clock()).time() >= time(9, 0):
            break
        sleep(8)
    return report("CAPTURE_RESULT_UNCONFIRMED", db_write=False)


if __name__ == "__main__":
    try:
        provenance.check_scheduled_head(os.environ["GITHUB_SHA"])
        q = run(os.environ)
        print("RRE_HANDOFF_STATUS", json.dumps(q, allow_nan=False), flush=True)
        if q["state"] in ("CAPTURE_NOT_CONFIRMED", "CAPTURE_RESULT_UNCONFIRMED", "AMBIGUOUS_MANUAL_RUN"):
            raise SystemExit(1)
    except Exception as exc:
        print("RRE_HANDOFF_BLOCKED", json.dumps(dict(error_type=type(exc).__name__, db_write=None, **SAFE)), flush=True)
        raise SystemExit(1) from None
