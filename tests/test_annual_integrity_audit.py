import gzip,hashlib,json,zipfile
import pytest
from nova_annual_integrity_audit import verify
def fixture(tmp_path,corrupt=False,extra=False):
    f=tmp_path/'test.zip';d='20261207';name='ETF/'+d+'.json.gz'
    body=gzip.compress(json.dumps(dict(service='ETF',day=d,OutBlock_1=[dict(BAS_DD=d,TDD_CLSPRC='100'),dict(BAS_DD=d,TDD_CLSPRC='')])).encode())
    m=dict(format='nova-krx-daily-json-gzip-v1',expected_requests=1,missing_requests=[],items=[dict(service='ETF',day=d,file=name,state='ok',rows=2,sha256=hashlib.sha256(body).hexdigest())])
    with zipfile.ZipFile(f,'w') as z:
        z.writestr('manifest.json',json.dumps(m));z.writestr(name,body+b'X' if corrupt else body)
        if extra:z.writestr('unexpected.txt','x')
    return f
def test_archive_member_verification_and_price_availability(tmp_path):
    q=verify(fixture(tmp_path))
    assert q['services']['ETF']['verified_members']==1 and q['services']['ETF']['missing_price_rows']==1
    assert not q['training_ready'] and not q['independent_calendar_verified']
def test_archive_rejects_hash_and_unmanifested_member(tmp_path):
    with pytest.raises(ValueError,match='DIGEST'):verify(fixture(tmp_path,corrupt=True))
    with pytest.raises(ValueError,match='MEMBER_INVENTORY'):verify(fixture(tmp_path,extra=True))
