"""Isolated long-model preopen capture and independent artifact verification.

This lane never writes to Postgres, contacts market-data providers, exports
symbols, scores outcomes, or authorizes trading. A missing receipt stays missing.
"""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import zipfile
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
from zoneinfo import ZoneInfo

import nova_long_frozen_forward as f
import nova_long_frozen_seed as seed
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_sre_morning import calendar as session_open
from nova_rre_artifact_provenance import GitHub, REPO, REPO_ID, utc

KST = ZoneInfo("Asia/Seoul")
WORKFLOW = ".github/workflows/nova-long-frozen-forward.yml"
MEMBER = "long-frozen-preopen.json"
ENDPOINT = "https://br-shy-unit-bihdm156.storage.c-5.ap-southeast-1.aws.neon.tech"
BUCKET = "nova-long-research"
OBJECT_KEY = "NOVA_long_frozen_seed_v1.zip"
SAFETY = dict(f.SAFETY, performance_verified=False, calendar_independently_certified=False)
MAX_BODY = 8192
MAX_ZIP = 32768


def canonical(q):
    return json.dumps(q, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def cohort(sessions=reviewed_sessions):
    first = date.fromisoformat(f.FIRST)
    end = first + timedelta(days=150)
    ds = list(sessions(first, end))
    f.need(ds == sorted(set(ds)) and len(ds) >= 65 and ds[0] == first
           and all(type(d) is date and first <= d <= end for d in ds), "COHORT_CALENDAR")
    return ds[:65]


def scope(now, *, sessions=reviewed_sessions, opening=session_open, capture=True):
    f.need(now.tzinfo is not None and now.utcoffset() is not None, "CLOCK")
    t = now.astimezone(KST)
    if capture and not time(8) <= t.time() < time(8, 55):
        return None
    ds = cohort(sessions)
    if t.date() not in ds[1:61]:
        return None
    i = ds.index(t.date())
    op = opening(t.date())
    f.need(op is not None and op.tzinfo is not None
           and op.astimezone(KST).date() == t.date(), "OPENING")
    if capture and op - t < timedelta(minutes=2):
        return None
    return ds[i-1].strftime("%Y%m%d"), ds[i].strftime("%Y%m%d"), op.isoformat()


def key(env):
    k = env.get("NOVA_LONG_FROZEN_KEY", "")
    f.need(re.fullmatch("[0-9a-fA-F]{64}", k) is not None, "KEY_CONFIGURATION")
    return bytes.fromhex(k)


def source_dsn(env):
    value = env.get("NOVA_ATR_SOURCE_READ_DSN", "")
    parsed = urlsplit(value)
    mode = parse_qs(parsed.query).get("sslmode", [])
    f.need(parsed.scheme in ("postgresql","postgres") and parsed.username == "nova_atr_source_reader"
           and parsed.path == "/neondb" and len(mode)==1 and mode[0] in ("require","verify-ca","verify-full"),
           "SOURCE_DSN_CONFIGURATION")
    return value


def pinned_source(source_sha, revision):
    f.need(re.fullmatch("[0-9a-f]{64}", source_sha) is not None, "SOURCE_SHA")
    f.need(re.fullmatch("[0-9a-f]{40}", revision) is not None, "REVIEWED_REVISION")
    return hashlib.sha256(canonical(dict(source_sha256=source_sha, reviewed_revision=revision))).hexdigest()


def check_head(pin, event_head):
    for h in (pin, event_head):
        f.need(re.fullmatch("[0-9a-f]{40}", h) is not None, "REVIEWED_REVISION")
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True, timeout=10).stdout.strip()
    f.need(head == pin, "CHECKOUT_PIN")
    for args in (["merge-base", "--is-ancestor", pin, event_head],
                 ["diff", "--exit-code", pin, event_head, "--", WORKFLOW],
                 ["diff", "--exit-code", "HEAD", "--"]):
        f.need(subprocess.run(["git", *args], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=15).returncode == 0,
               "SOURCE_REVISION")


def fetch_pack(env, path):
    """Only the exact private object, with explicit scoped credentials."""
    import boto3
    from botocore.config import Config
    access = env.get("NOVA_LONG_FROZEN_STORAGE_ID", "")
    secret = env.get("NOVA_LONG_FROZEN_STORAGE_SECRET", "")
    f.need(bool(access and secret), "STORAGE_CONFIGURATION")
    client = boto3.client("s3", endpoint_url=ENDPOINT, region_name="ap-southeast-1",
                          aws_access_key_id=access, aws_secret_access_key=secret,
                          config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                                        connect_timeout=8, read_timeout=25,
                                        retries={"total_max_attempts": 2}))
    # Neon requires branch-scoped SigV4 and path-style requests.
    result = client.get_object(Bucket=BUCKET, Key=OBJECT_KEY)
    body = result["Body"]
    try:
        f.need(0 < result["ContentLength"] <= seed.MAX_PACK, "STORAGE_OBJECT_SIZE")
        raw = body.read(seed.MAX_PACK+1)
        f.need(len(raw) == result["ContentLength"] and seed.sha(raw) == seed.PACK_SHA256,
               "STORAGE_OBJECT_HASH")
    finally:
        body.close()
        client.close()
    Path(path).write_bytes(raw)


def preflight(env, path, *, clock=lambda: datetime.now(KST), read=seed.read_prefix, load=seed.load):
    frames, _, days, panel, h = load(path)
    q = dict(state="SEED_VERIFIED_ONLY", seed_sha256=h,
             seed_sessions=len(days), stock_rows={m: len(x) for m,x in frames.items()},
             panel_counts={m: len(x) for m,x in panel.items()}, **SAFETY)
    del frames
    now = clock()
    sc = scope(now, capture=False)
    if sc is not None and now.astimezone(KST).time() >= time(8):
        d, _, _ = sc
        _, _, extended, _, source = read(path, source_dsn(env), d, now)
        q.update(state="PREFIX_VERIFIED_PREFLIGHT_ONLY", decision_day=d,
                 source_sha256=source, source_sessions=len(extended))
    return q


def capture(env, path, *, clock=lambda: datetime.now(KST), read=seed.read_prefix,
            select=f.select_prefix, scope_for=scope, fetch=fetch_pack):
    start = clock()
    sc = scope_for(start)
    if sc is None:
        return None
    d, e, op = sc
    signing_key = key(env)
    fetch(env, path)
    frames, index, days, panel, source = read(path, source_dsn(env), d, start)
    f.need(days[-1] == d, "DECISION_PREFIX")
    selections = select(frames, index, days, panel)
    end = clock()
    f.need(start <= end and scope_for(end) == sc, "CAPTURE_DEADLINE_PASSED")
    return f.draft(selections, d, e, op, end.isoformat(),
                   pinned_source(source, env["NOVA_LONG_FROZEN_REVIEWED_SHA"]), signing_key,
                   int(env["GITHUB_RUN_ID"]), days+[e])


def artifact_metadata(run, listing, run_id, now):
    f.need(type(run_id) is int and run_id > 0 and run["id"] == run_id
           and run["path"] == WORKFLOW and run["event"] == "schedule", "RUN_IDENTITY")
    f.need(run["repository"]["id"] == run["head_repository"]["id"] == REPO_ID
           and run["head_branch"] == "main" and run["run_attempt"] == 1
           and run["status"] == "completed" and run["conclusion"] == "success", "RUN_ORIGIN")
    f.need(listing["total_count"] == len(listing["artifacts"]) == 1, "ARTIFACT_COUNT")
    a = listing["artifacts"][0]
    link = a["workflow_run"]
    f.need(a["name"] == "long-frozen-preopen-"+str(run_id) and a["expired"] is False
           and type(a["id"]) is int and a["id"] > 0 and type(a["size_in_bytes"]) is int
           and 0 < a["size_in_bytes"] <= MAX_ZIP, "ARTIFACT")
    f.need(link["id"] == run_id and link["repository_id"] == link["head_repository_id"] == REPO_ID
           and link["head_branch"] == "main" and link["head_sha"] == run["head_sha"], "ARTIFACT_ORIGIN")
    created = utc(a["created_at"])
    started = utc(run["run_started_at"])
    f.need(utc(run["created_at"]) <= started <= created <= utc(run["updated_at"]) <= now, "ARTIFACT_CLOCK")
    dg = a["digest"]
    f.need(isinstance(dg,str) and re.fullmatch("sha256:[0-9a-f]{64}", dg) is not None, "ARTIFACT_HASH")
    return a["id"], a["size_in_bytes"], dg[7:], created, started, run["head_sha"]


def parse(data, size, digest):
    f.need(len(data) == size and 0 < size <= MAX_ZIP
           and hashlib.sha256(data).hexdigest() == digest, "ZIP_HASH")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        f.need(len(infos) == 1 and infos[0].filename == MEMBER and 0 < infos[0].file_size <= MAX_BODY
               and not infos[0].flag_bits & 1, "ZIP_MEMBER")
        body = z.read(infos[0])
    q = json.loads(body)
    f.need(isinstance(q,dict) and canonical(q) == body, "RECEIPT_CANONICAL")
    return q


def review(env, path, run_id, *, client, clock=lambda:datetime.now(KST),
           read=seed.read_prefix, select=f.select_prefix, scope_for=scope, head_check=check_head,
           fetch=fetch_pack):
    now = clock()
    run = client.get("/actions/runs/"+str(run_id))
    listing = client.get("/actions/runs/"+str(run_id)+"/artifacts?per_page=100")
    aid, size, dg, timestamp, started, head = artifact_metadata(run, listing, run_id, now)
    head_check(env["NOVA_LONG_FROZEN_REVIEWED_SHA"], head)
    q = parse(client.download(aid), size, dg)
    sc = scope_for(timestamp)
    f.need(sc is not None and sc == (q["decision_day"], q["entry_day"], q["opening"]), "ARTIFACT_PREOPEN")
    t = datetime.fromisoformat(q["created"])
    f.need(t.tzinfo is not None and started <= t <= timestamp and scope_for(t) == sc, "RECEIPT_CLOCK")
    d,e,op = sc
    fetch(env, path)
    frames,index,days,panel,source = read(path, source_dsn(env), d, t)
    f.need(days[-1] == d, "DECISION_PREFIX")
    rebuilt = f.draft(select(frames,index,days,panel),d,e,op,q["created"],
                       pinned_source(source,env["NOVA_LONG_FROZEN_REVIEWED_SHA"]),
                       key(env),run_id,days+[e])
    f.need(canonical(rebuilt) == canonical(q), "RECEIPT_RECONSTRUCTION")
    return dict(SAFETY, state="AUTHENTICATED_PREOPEN_RECEIPT_RESEARCH_ONLY",
                external_provenance_verified=True, decision_day=d, entry_day=e,
                run_id=run_id, artifact_id=aid, artifact_sha256=dg,
                artifact_created_at=timestamp.isoformat(), receipt_verified=True)


def find_capture(client, now):
    """Audit today's entry only; never substitute a receipt from another day."""
    t=now.astimezone(KST)
    start=datetime.combine(t.date(),time(8),KST).astimezone(timezone.utc)
    end=datetime.combine(t.date(),time(8,55),KST).astimezone(timezone.utc)
    query=urlencode(dict(branch="main",event="schedule",per_page=100,
                          created=start.isoformat()+".."+end.isoformat()))
    response=client.get("/actions/workflows/"+Path(WORKFLOW).name+"/runs?"+query)
    runs=response["workflow_runs"]
    f.need(response["total_count"]==len(runs)<=100,"RUN_INVENTORY")
    found=[]
    for run in runs:
        rid=run["id"]
        f.need(type(rid) is int and rid>0,"RUN_ID")
        listing=client.get("/actions/runs/"+str(rid)+"/artifacts?per_page=100")
        f.need(listing["total_count"]==len(listing["artifacts"])<=100,"ARTIFACT_INVENTORY")
        if any(a["name"]=="long-frozen-preopen-"+str(rid) for a in listing["artifacts"]):
            found.append(rid)
    f.need(len(found)<=1,"DUPLICATE_CAPTURE")
    return found[0] if found else None


def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("preflight","capture","review"))
    p.add_argument("--run-id",type=int,default=0)
    a=p.parse_args()
    env=os.environ
    try:
        f.need(env.get("GITHUB_REPOSITORY")==REPO and env.get("GITHUB_REF")=="refs/heads/main"
               and env.get("GITHUB_RUN_ATTEMPT")=="1","TRUSTED_MAIN")
        f.need(a.mode=="preflight" or env.get("NOVA_LONG_FROZEN_ENABLED")=="1","DISABLED")
        f.need(env.get("GITHUB_EVENT_NAME")=="schedule" if a.mode=="capture"
               else env.get("GITHUB_EVENT_NAME") in ("schedule","workflow_dispatch"),"EVENT")
        check_head(env["NOVA_LONG_FROZEN_REVIEWED_SHA"],env["GITHUB_SHA"])
        with tempfile.TemporaryDirectory(prefix="nova-long-frozen-") as tmp:
            pack=Path(tmp)/OBJECT_KEY
            if a.mode=="capture":
                q=capture(env,pack)
                if q is not None:
                    Path(env["RUNNER_TEMP"],MEMBER).write_bytes(canonical(q))
                with open(env["GITHUB_OUTPUT"],"a") as o:
                    o.write("committed="+str(q is not None).lower()+"\n")
                result=dict(state="DRAFT_CAPTURED" if q is not None else "OUTSIDE_CAPTURE_WINDOW",**SAFETY)
            elif a.mode=="preflight":
                fetch_pack(env,pack)
                result=preflight(env,pack)
            else:
                now=datetime.now(KST)
                client=GitHub(env["GH_TOKEN"])
                if a.run_id:
                    result=review(env,pack,a.run_id,client=client)
                elif scope(now,capture=False) is None or now.time()<time(9,15):
                    result=dict(state="OUTSIDE_REVIEW_WINDOW",**SAFETY)
                else:
                    rid=find_capture(client,now)
                    f.need(rid is not None,"MISSING_PREOPEN_RECEIPT")
                    result=review(env,pack,rid,client=client)
        print("LONG_FROZEN_STATUS",canonical(result).decode(),flush=True)
    except Exception as exc:
        # No exception messages or traces: source/SDK errors may expose secrets.
        message=str(exc) if type(exc) is ValueError else ""
        safe_errors={"MISSING_PREOPEN_RECEIPT","DUPLICATE_CAPTURE","CAPTURE_DEADLINE_PASSED",
                     "STORAGE_CONFIGURATION","KEY_CONFIGURATION","SOURCE_DSN_CONFIGURATION","SOURCE_IDENTITY","SOURCE_WRITE_PRIVILEGE",
                     "STORAGE_OBJECT_HASH","ARTIFACT_PREOPEN","RECEIPT_RECONSTRUCTION"}
        reason=message if message in safe_errors or re.fullmatch(r"MISSING_ARCHIVE_DAY:[0-9]{8}",message) else type(exc).__name__
        print("LONG_FROZEN_BLOCKED",canonical(dict(state="BLOCKED",reason=reason,**SAFETY)).decode(),flush=True)
        raise SystemExit(1) from None


if __name__=="__main__":
    main()
