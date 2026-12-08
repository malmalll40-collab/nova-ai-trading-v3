"""Canonical bounded forward evidence envelope, research only.
Preserves exact normalized panel inputs, reviewed sessions, source manifest,
policy identity and decision rows. No database writes or provider calls.
Source receipts are archive integrity evidence, not independent provenance.
"""
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import json,zlib
from krx_publication import KST,local
import nova_breadth_forward_snapshot as snap
import nova_breadth_verified_input as source
import nova_breadth_frozen_policy as frozen

VERSION='NOVA-BREADTH-EVIDENCE-V1'
MAX_RAW=4*1024*1024
MAX_PACKED=1024*1024
SEED_DAY='20261204'
# Also lock the input/decision adapters used in the evidence pipeline.
ADAPTERS={
    'nova_breadth_forward_snapshot.py':'e2ff20fc3914232926b0e90d90432339ccb51795',
    'nova_breadth_verified_input.py':'2597a29dd6f2490382b2f1d01bd5cea0bbdf9218',
    'nova_breadth_frozen_policy.py':'e4706ddd5a1e2cb7a5be2ffc79d35e73e0f22d2f',
    'nova_official_market_coverage.py':'7e72caae3f95bf28a4dc927cef199e5f02ecab25',
    'research_krx_archive.py':'b994dfe884060d72648253659ec0c10b22354236',
    'research_v30/volume_daily_stage.py':'0bf2d2886caa88bf12280a94340c0378f57a6de7',
}
def require(ok,code):
    if not ok:raise ValueError(code)

def identity():
    report=frozen.verify()
    for name,wanted in ADAPTERS.items():
        p=Path(__file__).resolve().parent/name
        require(p.is_file() and not p.is_symlink() and frozen.git_blob(p.read_bytes())==wanted,'ADAPTER_MISMATCH:'+name)
    return dict(policy=report,adapters=dict(ADAPTERS))

def matrix(history,days):
    require(set(history)==set(snap.PANEL) and days==sorted(set(days)) and 650<=len(days)<=720,'MATRIX_SCOPE')
    require(all(not(set(rows)-set(days)) for rows in history.values()),'UNKNOWN_DAY')
    out={s:[history[s].get(d) for d in days] for s in snap.PANEL}
    require(all(r is None or (isinstance(r,(tuple,list)) and len(r)==7 and all(type(x) is int for x in r))
                for rows in out.values() for r in rows),'MATRIX_ROW')
    return out

def verify_seed_prefix(rows,days):
    require(len(days)>=650 and days[649]==SEED_DAY and days[0]==snap.SEED_START,'SEED_DATES')
    require(snap.digest({s:rows[s][:650] for s in snap.PANEL})==frozen.SEED_INPUT_SHA,'SEED_CHANGED')
    require(snap.digest(snap.PANEL)==frozen.PANEL_SHA,'PANEL_CHANGED')

def assemble(history,days,report,decision,ident):
    rows=matrix(history,days)
    verify_seed_prefix(rows,days)
    require(report.get('archive_integrity_verified') is True and report['asof']==days[-1]
            and report['input_sha256']==snap.digest(rows) and report['panel_sha256']==frozen.PANEL_SHA
            and report['evidence_sha256']==snap.digest(report['source_evidence']),'SOURCE_MISMATCH')
    require(decision['asof']==days[-1] and decision['input_sha256']==report['input_sha256']
            and decision['panel_sha256']==frozen.PANEL_SHA,'DECISION_MISMATCH')
    envelope=dict(version=VERSION,days=days,inputs=rows,source=report,decision=decision,
                  identity=ident,prospective_qualified=False,signal_authorized=False,orders_enabled=False)
    raw=snap.canonical(envelope)
    require(len(raw)<=MAX_RAW,'RAW_LIMIT')
    packed=zlib.compress(raw,9)
    require(len(packed)<=MAX_PACKED,'PACKED_LIMIT')
    return packed,sha256(raw).hexdigest()

def unpack(packed,expected):
    require(type(packed) is bytes and 0<len(packed)<=MAX_PACKED,'PACKED_LIMIT')
    d=zlib.decompressobj()
    raw=d.decompress(packed,MAX_RAW+1)
    require(len(raw)<=MAX_RAW and d.eof and not d.unconsumed_tail and not d.unused_data,'COMPRESSED_BOUNDARY')
    require(sha256(raw).hexdigest()==expected,'ENVELOPE_DIGEST')
    obj=json.loads(raw)
    require(snap.canonical(obj)==raw and obj['version']==VERSION,'ENVELOPE_FORMAT')
    return obj

def verify(packed,expected):
    obj=unpack(packed,expected)
    require(obj['identity']==identity(),'IDENTITY_CHANGED')
    days=obj['days'];rows=obj['inputs']
    require(set(rows)==set(snap.PANEL) and all(len(v)==len(days) for v in rows.values()),'MATRIX_SCOPE')
    h={s:{d:tuple(r) for d,r in zip(days,rows[s]) if r is not None} for s in snap.PANEL}
    original=obj['decision']
    prepared=local(datetime.fromisoformat(original['prepared_at']))
    rebuilt=snap.prepare(h,days,now=prepared)
    require(rebuilt==original,'DECISION_REPLAY_MISMATCH')
    reconstructed,got=assemble(h,days,obj['source'],rebuilt,obj['identity'])
    require(got==expected,'REASSEMBLY_MISMATCH')
    return dict(state='EVIDENCE_REPLAY_OK',digest=got,bytes=len(packed),
                source_receipt_digest_consistent=True,source_archive_rechecked=False,independent_provenance_verified=False,
                prospective_qualified=False,signal_authorized=False,orders_enabled=False)

def build(dsn,*,now):
    ident=identity()
    asof,_=snap.schedule(now)
    h,days,report=source.load(dsn,asof,now=now)
    decision=snap.prepare(h,days,now=datetime.now(KST))
    packed,expected=assemble(h,days,report,decision,ident)
    result=verify(packed,expected)
    return packed,dict(result,source_archive_rechecked=True)
