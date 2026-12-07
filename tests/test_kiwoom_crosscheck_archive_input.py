from datetime import date
import pytest
import nova_kiwoom_crosscheck_archive_input as m

DAY=date(2026,12,4)
SYMBOL='005930.KS'
BAR=dict(Open=100,High=110,Low=90,Close=105,Volume=1000)
class Cursor:
    def __init__(self,krx='fixture',kis=None):
        self.krx=krx;self.kis=['fixture'] if kis is None else kis;self.calls=[]
    def execute(self,sql,args):self.calls.append((sql,args))
    def fetchone(self):return self.krx
    def fetchall(self):return self.kis

def setup(monkeypatch,kis=None,conflicts=()):
    monkeypatch.setattr(m,'publication_scope',lambda now:([],['20261204'],[]))
    monkeypatch.setattr(m,'history_rows',lambda *a:{SYMBOL:dict(BAR)})
    monkeypatch.setattr(m,'regular_rows',lambda *a:({SYMBOL:{'ohlcv':dict(BAR if kis is None else kis)}},list(conflicts)))

def read(c):
    return m.read_pair(c,symbol=SYMBOL,session_date=DAY,now=None)

def test_archive_pair_equal_but_legacy_scope_not_promoted(monkeypatch):
    setup(monkeypatch);c=Cursor()
    r,q=read(c)
    assert q['pair_values_match'] and q['state']=='PAIR_RESEARCH_ONLY'
    assert not r['KRX']['scope_verified'] and not r['KIS']['scope_verified']
    assert r['KRX']['archive_integrity_verified'] and r['KIS']['archive_integrity_verified']
    assert r['KRX']['scope']=='KRX_PUBLISHED_DAILY_RAW'
    assert not q['krx_regular_scope_verified']
    assert not q['live_promotion_authorized'] and len(c.calls)==2
    assert c.calls[1][1]==('2026-12-04',SYMBOL,m.RAW_LIMIT+1)

def test_archive_pair_mismatch_and_conflict(monkeypatch):
    setup(monkeypatch,dict(BAR,Close=104))
    r,q=read(Cursor())
    assert not q['pair_values_match'] and q['mismatch_fields']==['close']
    setup(monkeypatch,conflicts=[SYMBOL])
    r,q=read(Cursor())
    assert q['state']=='KIS_CONFLICT' and set(r)=={'KRX'}

def test_archive_pair_missing_unpublished_and_fractional_bar(monkeypatch):
    setup(monkeypatch);c=Cursor(krx=None)
    assert read(c)[1]['state']=='KRX_MISSING' and len(c.calls)==1
    monkeypatch.setattr(m,'publication_scope',lambda now:([],[],[]))
    c=Cursor()
    with pytest.raises(ValueError,match='UNPUBLISHED_SESSION'):read(c)
    assert not c.calls
    setup(monkeypatch,dict(BAR,Close=104.5))
    with pytest.raises(ValueError,match='NONINTEGER_BAR'):read(Cursor())
