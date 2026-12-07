from datetime import datetime,date,timedelta
import hashlib,json
import pytest
from krx_publication import KST
import nova_kiwoom_evidence_bundle as b
import nova_kiwoom_strength_chart as m

NOW=datetime(2026,12,9,8,10,tzinfo=KST)
DAYS=[date(2026,12,d) for d in (2,3,4,7,8)]
@pytest.fixture
def row(monkeypatch):
    old=b.ADAPTERS['strength']
    monkeypatch.setitem(b.ADAPTERS,'strength',(lambda *a:({'stk_cd':'005930'},DAYS),*old[1:]))
    observed=NOW-timedelta(seconds=10)
    raw=json.dumps({'return_code':0,'cntr_str_daly':[{'dt':d.strftime('%Y%m%d'),'cntr_str':str(100+i)} for i,d in enumerate(DAYS)]}).encode()
    body=json.dumps(b.normalized('strength',m.SYMBOL,observed,observed,raw)).encode()
    return (observed.date(),'strength',observed,hashlib.sha256(body).hexdigest(),body,observed+timedelta(seconds=1),observed-timedelta(seconds=1))

def test_projection_only_selected_fields(row):
    q=m.project(row,now=NOW)
    assert q['state']=='STORED_RESEARCH_ONLY' and q['integrity_verified']
    assert q['latest_native_strength']=='104' and len(q['series'])==5
    assert q['provider_calls']==0 and not q['signal_authorized'] and not q['unit_verified']
    assert not {'body','response_b64','request','report'}&set(q)

def test_projection_rejects_digest_and_future_or_missing_claim(row):
    for index,value in [(3,'0'*64),(5,NOW+timedelta(seconds=1)),(6,None)]:
        changed=list(row);changed[index]=value
        with pytest.raises(ValueError):m.project(changed,now=NOW)

def test_no_evidence_and_symbol_scope():
    q=m.project(None,now=NOW)
    assert q['state']=='NO_EVIDENCE' and q['series']==[] and q['provider_calls']==0
    with pytest.raises(ValueError,match='SYMBOL'):m.read('',symbol='000660.KS',now=NOW)
