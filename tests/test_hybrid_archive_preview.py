import hashlib,json
from datetime import datetime
from market_sessions import KST
from nova_hybrid_archive_preview import regular_rows,preview

def obs(symbol='005930.KS',close=110,key='a'*64):
    p=dict(symbol=symbol,day='2026-12-04',basis='KIS_REGULAR_MINUTE',fingerprint=key,
           ohlcv=dict(Open=100,High=120,Low=90,Close=close,Volume=1000))
    raw=json.dumps(p)
    return hashlib.sha256(raw.encode()).hexdigest(),key,raw

def test_regular_archive_rejects_conflicts_and_bad_hash():
    import pytest
    a,b=obs(),obs(key='b'*64)
    ready,conflicts=regular_rows([a,b],'2026-12-04')
    assert set(ready)=={'005930.KS'} and not conflicts
    ready,conflicts=regular_rows([a,obs(close=111,key='b'*64)],'2026-12-04')
    assert not ready and conflicts==['005930.KS']
    with pytest.raises(ValueError,match='KIS_DIGEST'):
        regular_rows([('0'*64,a[1],a[2])],'2026-12-04')

def test_preview_reads_only_five_archives_and_keeps_missing_history_blocked(monkeypatch):
    import nova_hybrid_archive_preview as module
    class Cursor:
        def __init__(self):self.calls=[]
        def execute(self,sql,args):self.calls.append((sql,args))
        def fetchall(self):return [obs(),obs(symbol='305720.KS',key='b'*64)]
        def fetchone(self):return ('bundle','hash',{},1)
    def history(record,day,wanted):
        from datetime import date
        return {'005930.KS':dict(day=date.fromisoformat(day).isoformat(),symbol='005930.KS',Open=100,High=110,Low=90,Close=100,shares=1000,delta=0)}
    monkeypatch.setattr(module,'history_rows',history)
    cur=Cursor()
    q=preview(cur,datetime(2026,12,6,19,tzinfo=KST))
    assert q['day']=='2026-12-04' and q['ready']==1 and q['observed_symbols']==2
    assert len(cur.calls)==6 and all(sql.startswith('SELECT ') for sql,_ in cur.calls)
    assert q['rows'][0]['metrics']['return_5d_pct']==10
    assert q['rows'][1]['reason']=='HISTORY_GAP'
    assert q['db_write'] is False and q['provider_calls']==0 and q['selection_authorized'] is False
