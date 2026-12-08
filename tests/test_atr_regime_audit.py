import hashlib, json
from datetime import date,timedelta
from pathlib import Path
import pytest
import nova_atr_regime_audit as m

def sample(monkeypatch):
    days=[(date(2020,1,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(729)]
    h=hashlib.sha256(','.join(days).encode()).hexdigest();s=hashlib.sha256(('X'*21+'S'*708).encode()).hexdigest()
    monkeypatch.setattr(m,'DATE_SHA',h);monkeypatch.setattr(m,'REGIME_SHA',{'KOSPI':s,'KOSDAQ':s})
    return days,dict(source_sha256=m.SOURCE_SHA,date_sha=h,markets={k:dict(sha=s,rle='X21,S708') for k in m.REGIME_SHA})
def test_regime_digest_and_alignment(monkeypatch):
    days,seed=sample(monkeypatch);q=m.decode(seed,days)
    assert q['KOSPI'][days[20]]=='X' and q['KOSPI'][days[21]]=='S'
    with pytest.raises(ValueError,match='INDEX_SCOPE'):m.decode(seed,list(reversed(days)))
    seed['markets']['KOSPI']['rle']='X21,D708'
    with pytest.raises(ValueError,match='REGIME_DIGEST'):m.decode(seed,days)
def test_malformed_rle(monkeypatch):
    days,seed=sample(monkeypatch);seed['markets']['KOSPI']['rle']='X21,S0'
    with pytest.raises(ValueError,match='RLE'):m.decode(seed,days)
def test_concentration_and_unknown():
    rows=[dict(state='TARGET',net=4.,stress=3.,gap_entry=False,market='KOSPI',code='A'),dict(state='STOP',net=-2.,stress=-3.,gap_entry=False,market='KOSPI',code='B'),dict(state='UNKNOWN_EXIT')]
    q=m.summarize(rows)
    assert q['unique_stocks']==2 and q['worst_leave_one_stock_stress_pct']==-3. and q['largest_stock_share_pct']==50.
    assert q['stress_unknown_exit_at_minus_100_pct']==-100/3
