"""Verify an attestation candidate via GitHub CLI; read-only, no formal activation."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from research_energy_pro.cloud_runner import KST, EXPECTED, conn, identity
from research_energy_pro.selector import PROTOCOL, canonical
from research_energy_pro.manual_outcome import verify_draft

REPO="malmalll40-collab/nova-ai-trading-v3"
WORKFLOW=REPO+"/.github/workflows/nova-energy-pro-draft.yml"
PREDICATE="https://github.com/"+REPO+"/attestation/draft-candidate/v1"
CLAIM=dict(kind="UNANCHORED_DRAFT_HASH_CANDIDATE",prospective_receipt=False,external_timestamp_verified=False)

def window(day):
    if day not in EXPECTED[1:]:raise ValueError("unconfigured day")
    d=date.fromisoformat(day)+timedelta(days=1)
    return datetime.combine(d,time(6),KST),datetime.combine(d,time(8),KST)

def parse_time(s):
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    if t.tzinfo is None:raise ValueError("timestamp must be timezone aware")
    return t

def command(path,commit):
    if not re.fullmatch(r"[a-f0-9]{40}",commit):raise ValueError("exact signer commit required")
    return ["gh","attestation","verify",str(path),"--repo",REPO,
            "--cert-identity","https://github.com/"+WORKFLOW+"@refs/heads/main",
            "--signer-digest",commit,"--source-digest",commit,
            "--source-ref","refs/heads/main","--deny-self-hosted-runners",
            "--predicate-type",PREDICATE,"--format","json"]

def assess_verified_json(records,day,digest,received_at):
    # Only call with successful gh attestation verify subprocess output.
    # This parser itself does not perform cryptographic verification.
    start,end=window(day)
    if received_at.tzinfo is None or not start<=received_at<end:
        raise ValueError("DB time outside original window")
    if not re.fullmatch(r"[a-f0-9]{64}",digest) or not isinstance(records,list) or not records:
        raise ValueError("invalid verification result")
    expected=[{"name":PROTOCOL+"/"+day+"/unanchored-draft","digest":{"sha256":digest}}]
    witnesses=[]
    for rec in records:
        try:
            v=rec["verificationResult"]
            s=v["statement"]
            if s["predicateType"]!=PREDICATE or s["predicate"]!=CLAIM or s["subject"]!=expected:
                continue
            for item in v["verifiedTimestamps"]:
                if item["type"] not in ("Tlog","TimestampAuthority"):continue
                t=parse_time(item["timestamp"])
                if start<=t<end and received_at<=t:witnesses.append(t)
        except (KeyError,TypeError,ValueError,AttributeError):
            continue
    if not witnesses:raise ValueError("no trusted timestamp in original window")
    return dict(status="VERIFIED_HASH_CANDIDATE_ONLY",day=day,sha256=digest,
        witness_at=min(witnesses).astimezone(KST).isoformat(),
        candidate_signature_and_timestamp_verified=True,
        prospective_receipt=False,formal_validation_ready=False,orders_enabled=False)

def run(dsn,day,commit):
    window(day)
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research")
        row=c.execute("SELECT payload,sha256,received_at FROM nova_energy_pro_draft.daily_draft WHERE day=%s",(date.fromisoformat(day).isoformat(),)).fetchone()
        if row is None:raise ValueError("no draft")
        body,digest,received=row
        payload=json.loads(body)
        s=verify_draft(payload,digest)
        if s["day"]!=day or canonical(payload)!=body or hashlib.sha256(body.encode()).hexdigest()!=digest:
            raise ValueError("DB identity")
    # gh hashes a private temporary file locally; only digest is queried.
    # Never print raw payload, CLI stderr, full verification JSON or secrets.
    with tempfile.TemporaryDirectory(prefix="nova-verify-") as directory:
        path=Path(directory)/"private-draft"
        with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as f:f.write(body.encode())
        proc=subprocess.run(command(path,commit),capture_output=True,timeout=90,check=False)
        if proc.returncode!=0:
            print("ANCHOR_CLI_VERIFICATION_FAILED; exit="+str(proc.returncode))
            raise RuntimeError("cryptographic verification failed")
        print("ANCHOR_CLI_CRYPTOGRAPHIC_CHECK_OK; checking statement and witness window")
        return assess_verified_json(json.loads(proc.stdout),day,digest,received)

def self_test():
    day="20261201";h="a"*64
    start,end=window(day);received=start+timedelta(minutes=1)
    v=dict(statement=dict(predicateType=PREDICATE,predicate=CLAIM,subject=[dict(name=PROTOCOL+"/"+day+"/unanchored-draft",digest=dict(sha256=h))]),
           verifiedTimestamps=[dict(type="Tlog",timestamp=(received+timedelta(seconds=1)).isoformat())])
    a=assess_verified_json([dict(verificationResult=v)],day,h,received)
    assert a["candidate_signature_and_timestamp_verified"] and not a["prospective_receipt"]
    for t in (start-timedelta(seconds=1),received-timedelta(seconds=1),end):
        bad=dict(v,verifiedTimestamps=[dict(type="Tlog",timestamp=t.isoformat())])
        try:assess_verified_json([dict(verificationResult=bad)],day,h,received)
        except ValueError:pass
        else:raise AssertionError("invalid timestamp accepted")
    for bad in (dict(v,verifiedTimestamps=[]),dict(v,verifiedTimestamps=[dict(type="workflow",timestamp=received.isoformat())]),dict(v,statement=dict(v["statement"],subject=[]))):
        try:assess_verified_json([dict(verificationResult=bad)],day,h,received)
        except ValueError:pass
        else:raise AssertionError("invalid verification accepted")
    args=command("private-draft","b"*40)
    assert "--signer-digest" in args and "--source-ref" in args and "--deny-self-hosted-runners" in args
    assert args[args.index("--cert-identity")+1]=="https://github.com/"+WORKFLOW+"@refs/heads/main"
    assert "--signer-repo" not in args and "--signer-workflow" not in args
    print("ANCHOR_VERIFIER_SYNTHETIC_OK; no real signature tested")

def main():
    p=argparse.ArgumentParser();p.add_argument("--day");p.add_argument("--signer-commit");p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test();return
    if not a.day or not a.signer_commit:p.error("explicit day and signer commit required")
    try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"],a.day,a.signer_commit),allow_nan=False))
    except Exception as e:print("ANCHOR_VERIFY_BLOCKED:",type(e).__name__);raise SystemExit(1) from None

if __name__=="__main__":main()
