from datetime import datetime
from market_sessions import KST
import nova_hybrid_read_cache as cache
from nova_hybrid_archive_reconcile import compare,preview

def test_cache_bounded_and_no_cross_session_or_failed_reuse(monkeypatch):
    tick=[0];day=['20261204'];calls=[]
    monkeypatch.setattr(cache,'_entry',None)
    monkeypatch.setattr(cache.monotonic_clock,'monotonic',lambda:tick[0])
    monkeypatch.setattr(cache,'targets',lambda now:{'completed':day[0]})
    def run(dsn,now):
        calls.append(dsn)
        return dict(day=datetime.strptime(day[0],'%Y%m%d').date().isoformat(),ready=1,missing_archive_days=[],conflicts=[],rows=[{'symbol':'005930.KS'}])
    monkeypatch.setattr(cache,'run',run)
    now=datetime(2026,12,6,20,tzinfo=KST)
    q=cache.read('fixture',now)
    assert q['read_cache']=='MISS'
    q['rows'].clear()
    tick[0]=5
    assert cache.read('fixture',now)['read_cache']=='HIT' and len(calls)==1
    assert cache.read('fixture',now)['rows']
    tick[0]=31
    assert cache.read('fixture',now)['read_cache']=='MISS' and len(calls)==2
    day[0]='20261207'
    assert cache.read('fixture',datetime(2026,12,7,19,tzinfo=KST))['read_cache']=='MISS' and len(calls)==3
    monkeypatch.setattr(cache,'run',lambda *a:dict(day='2026-12-07',ready=0,missing_archive_days=[],conflicts=[]))
    tick[0]=62
    assert cache.read('fixture',datetime(2026,12,7,19,tzinfo=KST))['read_cache']=='MISS'
    assert cache.read('fixture',datetime(2026,12,7,19,tzinfo=KST))['read_cache']=='MISS'

def test_reconciliation_keeps_price_and_volume_separate_and_blocks_unpublished():
    import pytest
    bar=dict(Open=100,High=110,Low=90,Close=105,Volume=900)
    q=compare('2026-12-03',{'005930.KS':{'ohlcv':bar},'305720.KS':{'ohlcv':bar}},
              {'005930.KS':dict(bar,Volume=1000)},['000660.KS'])
    assert q['observed']==3 and q['compared']==1 and q['exact_ohlc']==1 and q['exact_volume']==0
    assert q['volume_lower']==1 and q['rows'][0]['volume_ratio']==.9
    assert not q['selection_authorized'] and not q['orders_enabled'] and not q['db_write']
    class NoRead:
        def execute(self,*args):raise AssertionError('premature read')
    with pytest.raises(ValueError,match='REFERENCE_NOT_ELIGIBLE'):
        preview(NoRead(),'20261204',datetime(2026,12,6,20,tzinfo=KST))
