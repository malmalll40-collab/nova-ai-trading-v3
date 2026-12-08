from datetime import date,timedelta
from hashlib import sha256
import zlib
import pytest
import nova_breadth_forward_evidence as m

def fixture(monkeypatch):
    days=[(date(2024,4,3)+timedelta(days=i)).strftime('%Y%m%d') for i in range(649)]+['20261204','20261207']
    history={s:{d:(100,101,99,100,1000,10000,0) for d in days} for s in m.snap.PANEL}
    rows=m.matrix(history,days)
    monkeypatch.setattr(m.frozen,'SEED_INPUT_SHA',m.snap.digest({s:v[:650] for s,v in rows.items()}))
    monkeypatch.setattr(m.frozen,'PANEL_SHA',m.snap.digest(m.snap.PANEL))
    source=dict(asof=days[-1],archive_integrity_verified=True,input_sha256=m.snap.digest(rows),
                panel_sha256=m.frozen.PANEL_SHA,source_evidence={'fixture':True})
    source['evidence_sha256']=m.snap.digest(source['source_evidence'])
    decision=dict(asof=days[-1],input_sha256=source['input_sha256'],panel_sha256=source['panel_sha256'],
                  prepared_at='2026-12-08T08:20:00+09:00',rows=[])
    ident={'fixture':True}
    monkeypatch.setattr(m,'identity',lambda:ident)
    monkeypatch.setattr(m.snap,'prepare',lambda *a,**k:decision)
    return history,days,source,decision,ident

def test_evidence_roundtrip_and_seed_mutation(monkeypatch):
    h,days,source,decision,ident=fixture(monkeypatch)
    packed,digest=m.assemble(h,days,source,decision,ident)
    q=m.verify(packed,digest)
    assert q['state']=='EVIDENCE_REPLAY_OK' and not q['prospective_qualified']
    assert not q['source_archive_rechecked']
    assert m.unpack(packed,digest)['inputs'][m.snap.PANEL[0]][0]==[100,101,99,100,1000,10000,0]
    h[m.snap.PANEL[0]][days[0]]=(100,101,99,100,1001,10000,0)
    with pytest.raises(ValueError,match='SEED_CHANGED'):m.assemble(h,days,source,decision,ident)

def test_evidence_rejects_tampering_and_trailing_stream(monkeypatch):
    h,days,source,decision,ident=fixture(monkeypatch)
    packed,digest=m.assemble(h,days,source,decision,ident)
    with pytest.raises(ValueError,match='ENVELOPE_DIGEST'):m.unpack(packed,'0'*64)
    with pytest.raises(ValueError,match='COMPRESSED_BOUNDARY'):m.unpack(packed+zlib.compress(b'extra'),digest)
    monkeypatch.setattr(m,'MAX_RAW',32)
    with pytest.raises(ValueError,match='COMPRESSED_BOUNDARY'):m.unpack(packed,digest)

def test_evidence_rejects_changed_source_and_decisions(monkeypatch):
    h,days,source,decision,ident=fixture(monkeypatch)
    with pytest.raises(ValueError,match='SOURCE_MISMATCH'):m.assemble(h,days,dict(source,evidence_sha256='bad'),decision,ident)
    with pytest.raises(ValueError,match='DECISION_MISMATCH'):m.assemble(h,days,source,dict(decision,input_sha256='bad'),ident)
    packed,digest=m.assemble(h,days,source,decision,ident)
    monkeypatch.setattr(m.snap,'prepare',lambda *a,**k:dict(decision,rows=['changed']))
    with pytest.raises(ValueError,match='DECISION_REPLAY_MISMATCH'):m.verify(packed,digest)
