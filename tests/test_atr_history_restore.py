import hashlib
from pathlib import Path
import pytest
import nova_atr_history_restore as m

def test_exact_member_reconstruction_and_existing_destination(tmp_path,monkeypatch):
    name='KOSPI_2023.csv';monkeypatch.setattr(m,'MEMBERS',{name})
    raw=[b'header\nfirst\n',b'header\nsecond\n']
    whole=b'header\nfirst\nsecond\n';h=hashlib.sha256(whole).hexdigest()
    chunks=[dict(file=str(i),source_member=name,month=str(i),rows=1,raw_sha256=str(i)) for i in range(2)]
    manifest=dict(members={name:dict(rows=2,sha256=h)},chunks=chunks)
    monkeypatch.setattr(m.a,'chunk',lambda b,x:b)
    def fetch(k):return raw[int(k)],1,k
    assert m.restore_members(manifest,fetch,tmp_path)=={name:h}
    assert (tmp_path/name).read_bytes()==whole
    with pytest.raises(ValueError,match='DESTINATION_EXISTS'):m.restore_members(manifest,fetch,tmp_path)

def test_member_digest_mismatch(tmp_path,monkeypatch):
    name='KOSDAQ_2023.csv';monkeypatch.setattr(m,'MEMBERS',{name})
    manifest=dict(members={name:dict(rows=1,sha256='a'*64)},chunks=[dict(file='x',source_member=name,month='1',rows=1,raw_sha256='b')])
    monkeypatch.setattr(m.a,'chunk',lambda b,x:b)
    with pytest.raises(ValueError,match='MEMBER_RECONSTRUCTION_HASH'):m.restore_members(manifest,lambda k:(b'header\ndata\n',1,'b'),tmp_path)
