"""Explicit historical rehearsal of actual archive inputs; no storage or
prospective classification. Simulated schedule only for the Dec4 seed replay.
"""
from datetime import datetime
from unittest.mock import patch
from krx_publication import KST
import nova_breadth_forward_evidence as evidence
import nova_breadth_forward_snapshot as snap
import nova_breadth_verified_input as source

def run(dsn):
    identity=evidence.identity()
    h,days,report=source.load(dsn,'20261204',now=datetime.now(KST))
    # Hypothetical clock for rehearsal; receipt dates were read at real now.
    # This is deliberately NOT proof these inputs existed at the simulated time.
    simulated=datetime(2026,12,7,8,40,tzinfo=KST)
    opened=simulated.replace(hour=9,minute=0)
    with patch.object(snap,'schedule',return_value=('20261204',opened)):
        decision=snap.prepare(h,days,now=simulated)
        packed,digest=evidence.assemble(h,days,report,decision,identity)
        result=evidence.verify(packed,digest)
    return dict(result,state='HISTORICAL_REHEARSAL_ONLY',asof='20261204',
                symbols=len(decision['rows']),sessions=len(days),
                evaluated=sum(r['state']=='EVALUATED' for r in decision['rows']),
                baseline=sum(r['baseline'] for r in decision['rows']),
                exclude_weak=sum(r['exclude_weak'] for r in decision['rows']),
                mixed_only=sum(r['mixed_only'] for r in decision['rows']),
                simulated_clock=True,source_archive_rechecked=True,
                prospective_qualified=False,db_write=False,provider_calls=0)

if __name__=='__main__':
    import os,json
    try:print(json.dumps(run(os.environ['NOVA_VOLUME_RESEARCH_DSN']),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(state='HISTORICAL_REHEARSAL_BLOCKED',error_type=type(exc).__name__,db_write=False,provider_calls=0)))
        raise SystemExit(1) from None
