"""Public synthetic attestation smoke test, never a research receipt.

The workflow signs only a deterministic non-market fixture. This checks the
real GitHub/Sigstore integration independently of Neon, KRX and market hours.
"""
import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from research_energy_pro.anchor_verifier import parse_time, REPO

WORKFLOW=REPO+"/.github/workflows/nova-signature-preflight.yml"
PREDICATE="https://github.com/"+REPO+"/attestation/synthetic-preflight/v1"
CLAIM={"kind":"PUBLIC_SYNTHETIC_PREFLIGHT_ONLY","prospective_receipt":False,"orders_enabled":False}

def fixture(run_id,attempt):
    if not re.fullmatch(r"[1-9][0-9]*",run_id) or not re.fullmatch(r"[1-9][0-9]*",attempt):
        raise ValueError("run identity")
    name="NOVA-PUBLIC-SYNTHETIC-PREFLIGHT/"+run_id+"/"+attempt
    body=json.dumps(dict(kind="PUBLIC_SYNTHETIC_PREFLIGHT_ONLY",name=name),sort_keys=True,separators=(",",":")).encode()
    return name,body,hashlib.sha256(body).hexdigest()

def assess(records,name,digest,now):
    if not isinstance(records,list) or not records or now.tzinfo is None:
        raise ValueError("verification result")
    expected=[dict(name=name,digest=dict(sha256=digest))]
    witnesses=[]
    for rec in records:
        try:
            v=rec["verificationResult"];s=v["statement"]
            if s["predicateType"]!=PREDICATE or s["predicate"]!=CLAIM or s["subject"]!=expected:continue
            for item in v["verifiedTimestamps"]:
                if item["type"] not in ("Tlog","TimestampAuthority"):continue
                t=parse_time(item["timestamp"])
                if now-timedelta(minutes=15)<=t<=now+timedelta(seconds=5):
                    witnesses.append(t)
        except (KeyError,TypeError,ValueError,AttributeError):
            continue
    if not witnesses:raise ValueError("no fresh cryptographically verified timestamp")
    return dict(status="SYNTHETIC_EXTERNAL_SIGNATURE_VERIFIED",witness_at=min(witnesses).isoformat(),
                prospective_receipt=False,formal_validation_ready=False,orders_enabled=False)

def verify(run_id,attempt,commit):
    if not re.fullmatch(r"[0-9a-f]{40}",commit):raise ValueError("commit identity")
    name,body,digest=fixture(run_id,attempt)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"synthetic-fixture";p.write_bytes(body)
        cmd=["gh","attestation","verify",str(p),"--repo",REPO,"--cert-identity","https://github.com/"+WORKFLOW+"@refs/heads/main",
             "--signer-digest",commit,"--source-digest",commit,
             "--source-ref","refs/heads/main","--deny-self-hosted-runners",
             "--predicate-type",PREDICATE,"--format","json"]
        r=subprocess.run(cmd,capture_output=True,timeout=90,check=False)
        if r.returncode:
            print("SYNTHETIC_CLI_VERIFICATION_FAILED; exit="+str(r.returncode))
            raise ValueError("cryptographic verification failed")
        print("SYNTHETIC_CLI_CRYPTOGRAPHIC_CHECK_OK; checking statement and witness window")
        return assess(json.loads(r.stdout),name,digest,datetime.now(timezone.utc))

def self_test():
    name,body,d=fixture("123","1")
    assert fixture("123","2")[2]!=d
    now=datetime.now(timezone.utc)
    v=dict(statement=dict(predicateType=PREDICATE,predicate=CLAIM,subject=[dict(name=name,digest=dict(sha256=d))]),
           verifiedTimestamps=[dict(type="Tlog",timestamp=now.isoformat())])
    assert not assess([dict(verificationResult=v)],name,d,now)["prospective_receipt"]
    for bad in (dict(v,verifiedTimestamps=[]),dict(v,statement=dict(v["statement"],predicateType="other")),
                dict(v,verifiedTimestamps=[dict(type="Tlog",timestamp=(now-timedelta(minutes=20)).isoformat())])):
        try:assess([dict(verificationResult=bad)],name,d,now)
        except ValueError:pass
        else:raise AssertionError("invalid synthetic witness")
    print("SYNTHETIC_SIGNATURE_PARSER_OK; not an actual external verification")

def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--fixture",action="store_true");p.add_argument("--run-id");p.add_argument("--attempt");p.add_argument("--commit");a=p.parse_args()
    if a.self_test:self_test();return
    try:
        if a.fixture:
            n,_,d=fixture(a.run_id,a.attempt)
            print("name="+n);print("digest=sha256:"+d)
        else:print(json.dumps(verify(a.run_id,a.attempt,a.commit)))
    except Exception as e:
        print("SYNTHETIC_SIGNATURE_BLOCKED:",type(e).__name__);raise SystemExit(1) from None

if __name__=="__main__":main()
