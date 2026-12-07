from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import pytest
import nova_official_swing_input as m

def test_official_batch_reads_each_daily_archive_once_and_keeps_blocked_symbol(monkeypatch):
    days=[d.strftime('%Y%m%d') for d in pd.bdate_range(end='2027-08-02',periods=110)]
    symbols=('005930.KS','000660.KS')
    seen=[]
    class Cur:
        def execute(self,sql,args):
            assert 'nova_krx_daily_v1.daily' in sql
            self.day=args[0];seen.append(self.day)
        def fetchone(self):return self.day
    @contextmanager
    def tx(dsn):yield Cur()
    def history(row,day,wanted):
        assert row==day and wanted==set(symbols)
        base=dict(day=pd.Timestamp(day).date().isoformat(),Open=100,High=110,Low=90,Close=100,Volume=1000,shares=1000,delta=0)
        return {s:dict(base,symbol=s) for s in symbols if s!=symbols[1] or day!=days[10]}
    monkeypatch.setattr(m.archive,'tx',tx)
    monkeypatch.setattr(m,'history_rows',history)
    monkeypatch.setattr(m,'targets',lambda now:dict(calendar_verified=True,completed=days[-1]))
    monkeypatch.setattr(m,'publication_scope',lambda now:([],days,[]))
    monkeypatch.setattr(m,'get_krx_calendar',lambda day:None)
    monkeypatch.setattr(m,'session_window',lambda cal,target:days)
    frames,q=m.load_many('fixture',symbols,datetime(2027,8,3,9,tzinfo=ZoneInfo('Asia/Seoul')))
    assert seen==days and q['archive_payload_reads']==110
    assert len(frames[symbols[0]])==110 and q['blocked']=={symbols[1]:'HISTORY_GAP'}
    assert q['provider_calls']==q['minute_calls']==0 and not q['signal_authorized']

def test_official_batch_rejects_invalid_or_oversized_scope_before_database():
    for symbols in ([],['005930.KS','005930.KS'],['invalid'],[f'{i:06}.KS' for i in range(61)]):
        with pytest.raises(ValueError,match='SYMBOL_SCOPE'):m.load_many('fixture',symbols,None)
