from datetime import date,datetime
import pytest
import nova_program_file_intake as m
from krx_publication import KST
DAYS=['20261127','20261130','20261201','20261202','20261203']
NOW=datetime(2026,12,7,7,tzinfo=KST)
def data(rows=None):
    rows=rows if rows is not None else [f'{d},000660.KS,KOSPI,KRX,SHARES,120,100,20' for d in DAYS]
    return (','.join(m.COLUMNS)+'\n'+'\n'.join(rows)+'\n').encode()
@pytest.fixture(autouse=True)
def calendar(monkeypatch):
    monkeypatch.setattr(m,'get_krx_session_dates',lambda *a:[date.fromisoformat(x) for x in DAYS+['20261204','20261207']])
def review(raw,now=NOW):
    return m.review(raw,source='KIWOOM',source_sha256='a'*64,now=now)
def test_valid_five_day_file_research_only():
    r=review(data())
    assert r['program']['net_shares_5d']==100 and r['program']['positive_days_5d']==5
    assert r['normalized_rows_validated'] and not r['program_data_verified'] and not r['orders_enabled']
    assert r['observed_at']==NOW.isoformat() and r['provider_calls']==0
def test_reject_bad_headers_and_unit():
    with pytest.raises(ValueError):review(data().replace(b'buy_shares',b'buy_amt'))
    with pytest.raises(ValueError):review(data().replace(b'SHARES',b'KRW'))
def test_reject_exchange_scope_and_market():
    with pytest.raises(ValueError):review(data().replace(b',KRX,',b',SOR,'))
    with pytest.raises(ValueError):review(data().replace(b'KOSPI',b'KOSDAQ'))
def test_reject_missing_and_duplicates():
    rows=data().decode().splitlines()[1:]
    with pytest.raises(ValueError):review(data(rows[:-1]))
    with pytest.raises(ValueError):review(data(rows[:-1]+[rows[-2]]))
def test_reject_accounting():
    with pytest.raises(ValueError):review(data().replace(b',120,100,20',b',120,100,21'))
def test_reject_future_or_unpublished():
    with pytest.raises(ValueError):review(data().replace(b'20261203',b'20261204'))
    with pytest.raises(ValueError):review(data().replace(b'20261203',b'20261207'))
def test_original_source_digest_and_mixed_symbol():
    with pytest.raises(ValueError):m.review(data(),source='KIWOOM',source_sha256='wrong',now=NOW)
    with pytest.raises(ValueError):review(data().replace(b'000660.KS',b'005930.KS',1))
