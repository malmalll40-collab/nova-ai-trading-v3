"""Hash-only attestation candidate. Not a formal receipt or time verification."""
import re
from datetime import datetime
from research_energy_pro.cloud_runner import KST, target
from research_energy_pro.selector import PROTOCOL

def candidate(day,digest,now):
    if now.tzinfo is None or target(now)!=day or not re.fullmatch(r"[0-9a-f]{64}",digest):
        raise ValueError("invalid candidate or expired window")
    return dict(subject_name=PROTOCOL+"/"+day+"/unanchored-draft",
                subject_digest="sha256:"+digest,
                prospective_receipt=False,external_timestamp_verified=False)

def self_test():
    t=datetime(2026,12,2,7,15,tzinfo=KST)
    c=candidate("20261201","a"*64,t)
    assert c["subject_digest"]=="sha256:"+"a"*64 and not c["prospective_receipt"]
    for d,h,when in [("20261130","a"*64,t),("20261201","X"*64,t),("20261201","a"*64,t.replace(hour=8))]:
        try:candidate(d,h,when)
        except ValueError:pass
        else:raise AssertionError("invalid candidate accepted")
    print("ANCHOR_CANDIDATE_SYNTHETIC_OK; no signed timestamp verified")

if __name__=="__main__":self_test()
