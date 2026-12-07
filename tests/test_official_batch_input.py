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

def test_batch_monthly_parser_matches_single_symbol_and_preserves_invalid_row():
    import csv,io
    from research_krx_archive import HEADER
    fields=HEADER.split(',')
    buffer=io.StringIO(newline='')
    writer=csv.DictWriter(buffer,fieldnames=fields);writer.writeheader()
    for code,volume in [('005930','1,000'),('000660','2,000'),('000001','bad')]:
        writer.writerow(dict(market='KOSPI',BAS_DD='20261125',ISU_CD=code,ISU_NM='fixture',MKT_NM='KOSPI',SECT_TP_NM='fixture',
            TDD_CLSPRC='100',CMPPREVDD_PRC='0',FLUC_RT='0',TDD_OPNPRC='100',TDD_HGPRC='110',TDD_LWPRC='90',
            ACC_TRDVOL=volume,ACC_TRDVAL='100000',MKTCAP='100000',LIST_SHRS='1000'))
    body=buffer.getvalue().encode()
    symbols={'005930.KS','000660.KS','000001.KS'}
    batch=m.collect_old_rows(body,'KOSPI',symbols,{'20261125'})
    for s in ('005930.KS','000660.KS'):
        assert batch[s]==m.old_rows(body,'KOSPI',s,{'20261125'})
    assert len(batch['000001.KS'])==1 and batch['000001.KS'][0]['Volume'] is None

def test_official_previous_published_reference_never_implicit(monkeypatch):
    monkeypatch.setattr(m,'targets',lambda now:dict(calendar_verified=True,completed='20261207'))
    monkeypatch.setattr(m,'publication_scope',lambda now:([],['20261203','20261204'],[]))
    with pytest.raises(ValueError,match='LATEST_OFFICIAL_NOT_YET_PUBLISHED'):
        m.research_target(None)
    assert m.research_target(None,allow_previous_published=True)==('20261204','20261207')
    monkeypatch.setattr(m,'publication_scope',lambda now:([],['20261204','20261207'],[]))
    assert m.research_target(None)==('20261207','20261207')

def test_long_official_validation_preserves_strict_share_guard():
    days=[d.date().isoformat() for d in pd.bdate_range(end='2026-12-04',periods=650)]
    rows=[dict(day=d,symbol='005930.KS',Open=100,High=110,Low=90,Close=100,Volume=1000,shares=1000,delta=0) for d in days]
    assert len(m.validate(rows,days,'005930.KS',window=650))==650
    with pytest.raises(ValueError,match='CALENDAR_WINDOW'):m.validate(rows,days,'005930.KS')
    rows[-1]['shares']=2000
    with pytest.raises(ValueError,match='SHARE_CHANGE'):m.validate(rows,days,'005930.KS',window=650)
