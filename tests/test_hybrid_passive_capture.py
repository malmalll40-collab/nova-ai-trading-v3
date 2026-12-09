from datetime import datetime
from market_sessions import KST
import pandas as pd
import nova_hybrid_passive_capture as c
import nova_hybrid_archive_preview as p
import hashlib,json
def obs(symbol,key,close=110):
    raw=json.dumps(dict(symbol=symbol,day='2026-12-04',basis='KIS_REGULAR_MINUTE',fingerprint=key,ohlcv=dict(Open=100,High=120,Low=90,Close=close,Volume=1000)))
    return hashlib.sha256(raw.encode()).hexdigest(),key,raw

def test_passive_capture_only_fresh_verified_completed_and_no_cached_rewrites(monkeypatch):
    calls=[]
    monkeypatch.setattr(c,'targets',lambda now:{'calendar_verified':True,'completed':'20261204'})
    monkeypatch.setattr(c,'save_regular',lambda *a:calls.append(a) or 'SAVED')
    b=pd.DataFrame({'Close':[100]},index=pd.to_datetime(['2026-12-04']))
    g=dict(verified=True,signal_hold=False,regular_volume_verified=True,verification_basis='KIS_REGULAR_MINUTE',latest_date='2026-12-04',raw_scan_freshness={'stale':False},scan_asof='20261204')
    now=datetime(2026,12,6,20,tzinfo=KST)
    assert c.capture_latest('005930.KS',b,g,now,source='chart')=='SAVED'
    assert c.capture_latest('005930.KS',b,g,now,source='scan')=='SAVED'
    for q in (dict(g,scan_cache={'state':'HIT'}),dict(g,raw_scan_freshness={'stale':True}),dict(g,signal_hold=True),dict(g,archive_reused=True),dict(g,latest_date='2026-12-03'),dict(g,minute_coverage={'zero_proofs':[1]})):
        assert c.capture_latest('005930.KS',b,q,now,source='scan')=='SKIPPED'
    assert c.capture_latest('005930.KS',b,g,datetime(2026,12,4,17,tzinfo=KST),source='chart')=='SKIPPED'
    assert len(calls)==2

def test_bounded_observation_sample_handles_repeated_fingerprints_without_hiding_conflict():
    import pytest
    rows=[obs(symbol=f'{i:06d}.KS',key='a'*64) for i in range(60)]
    rows.extend([obs(symbol='000000.KS',key='b'*64),obs(symbol='000000.KS',key='c'*64,close=111)])
    class Cur:
        def execute(self,sql,args):
            assert sql.startswith('SELECT ') and args==('2026-12-04','2026-12-04',60,241)
        def fetchall(self):return rows
    a,b=p.read_observations(Cur(),'2026-12-04')
    assert len(a)==59 and b==['000000.KS']
    rows.extend([rows[0]]*179)
    with pytest.raises(ValueError,match='OBSERVATION_LIMIT'):p.read_observations(Cur(),'2026-12-04')


def test_previous_session_scan_capture_reuses_verified_bar_after_close(monkeypatch):
    calls=[]
    monkeypatch.setattr(c,'targets',lambda now:{'calendar_verified':True,'completed':'20261209'})
    monkeypatch.setattr(c,'save_regular',lambda *a:calls.append(a) or 'SAVED')
    b=pd.DataFrame({'Close':[100]},index=pd.to_datetime(['2026-12-08']))
    raw={'stale':False,'state':'T_PLUS_ONE_ALIGNED','asof':'2026-12-08','session_gap':1}
    g=dict(verified=True,signal_hold=False,regular_volume_verified=True,verification_basis='KIS_REGULAR_MINUTE',
        latest_date='2026-12-08',raw_scan_freshness=raw,scan_asof='20261208',scan_cache={'state':'MISS'})
    now=datetime(2026,12,9,21,tzinfo=KST)
    assert c.capture_latest('005930.KS',b,g,now,source='scan')=='SAVED'
    assert c.capture_latest('005930.KS',b,g,now,source='chart')=='SKIPPED'
    assert len(calls)==1

def test_previous_session_capture_blocks_unsafe_or_older_scope(monkeypatch):
    monkeypatch.setattr(c,'targets',lambda now:{'calendar_verified':True,'completed':'20261209'})
    def forbidden(*a):raise AssertionError('unsafe archive')
    monkeypatch.setattr(c,'save_regular',forbidden)
    b=pd.DataFrame({'Close':[100]},index=pd.to_datetime(['2026-12-08']))
    raw={'stale':False,'state':'T_PLUS_ONE_ALIGNED','asof':'2026-12-08','session_gap':1}
    g=dict(verified=True,signal_hold=False,regular_volume_verified=True,verification_basis='KIS_REGULAR_MINUTE',
        latest_date='2026-12-08',raw_scan_freshness=raw,scan_asof='20261208')
    now=datetime(2026,12,9,21,tzinfo=KST)
    for q in (dict(g,verified=False),dict(g,signal_hold=True),dict(g,archive_reused=True),
              dict(g,regular_volume_verified=False),dict(g,scan_cache={'state':'HIT'}),
              dict(g,minute_coverage={'zero_proofs':[1]}),dict(g,scan_asof='20261209'),
              dict(g,raw_scan_freshness=dict(raw,stale=True)),
              dict(g,raw_scan_freshness=dict(raw,asof='2026-12-07')),
              dict(g,raw_scan_freshness=dict(raw,session_gap=2)),
              dict(g,raw_scan_freshness=dict(raw,state='UNKNOWN'))):
        assert c.capture_latest('005930.KS',b,q,now,source='scan')=='SKIPPED'
    old=b.copy();old.index=pd.to_datetime(['2026-12-07'])
    q=dict(g,latest_date='2026-12-07',scan_asof='20261207',raw_scan_freshness=dict(raw,asof='2026-12-07'))
    assert c.capture_latest('005930.KS',old,q,now,source='scan')=='SKIPPED'
