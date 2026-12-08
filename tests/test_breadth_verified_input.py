from datetime import datetime,date
import pytest
import nova_breadth_verified_input as m
from krx_publication import KST

class Result:
    def __init__(self,data):self.data=data
    def fetchone(self):return self.data
    def fetchall(self):return self.data

class Connection:
    def __init__(self,received,records):
        self.received=received;self.records=records
    def execute(self,sql,args):
        if 'snapshot' in sql:return Result(('a'*64,self.received))
        if 'stock' in sql:return Result(self.records)
        raise AssertionError(sql)

def test_verified_stage_checks_received_time_and_payload_digest(monkeypatch):
    now=datetime(2026,12,9,8,20,tzinfo=KST)
    c=Connection(now,[])
    history={s:{} for s in m.PANEL}
    monkeypatch.setattr(m,'verify',lambda *a:dict(payload_sha256='a'*64,index_rows=2,stock_rows=2772))
    assert m.verified_daily(c,history,'20261208',now)['stock_rows']==2772
    c.received=now.replace(hour=9)
    with pytest.raises(ValueError,match='STAGE_NOT_AVAILABLE_AT_CUTOFF'):m.verified_daily(c,history,'20261208',now)
    c.received=now
    monkeypatch.setattr(m,'verify',lambda *a:dict(payload_sha256='b'*64,index_rows=2,stock_rows=2772))
    with pytest.raises(ValueError,match='STAGE_DIGEST'):m.verified_daily(c,history,'20261208',now)

def test_stage_row_key_and_duplicate_blocked(monkeypatch):
    now=datetime(2026,12,9,8,20,tzinfo=KST)
    history={s:{} for s in m.PANEL}
    monkeypatch.setattr(m,'verify',lambda *a:dict(payload_sha256='a'*64,index_rows=2,stock_rows=2772))
    p=dict(ISU_CD='005930',market='KOSPI',BAS_DD='20261208',TDD_OPNPRC='100',TDD_HGPRC='110',TDD_LWPRC='90',TDD_CLSPRC='101',ACC_TRDVOL='1000',LIST_SHRS='10000',CMPPREVDD_PRC='1')
    c=Connection(now,[('005930','KOSPI',p)])
    m.verified_daily(c,history,'20261208',now)
    assert history['005930.KS']['20261208']==(100,110,90,101,1000,10000,1)
    with pytest.raises(ValueError,match='DUPLICATE_OR_SCOPE'):m.verified_daily(c,history,'20261208',now)
    p['BAS_DD']='20261207'
    with pytest.raises(ValueError,match='ROW_ID'):m.verified_daily(c,history,'20261208',now)

def test_reviewed_calendar_removes_only_explicit_closures(monkeypatch):
    monkeypatch.setattr(m,'get_krx_session_dates',lambda a,b:[date(2024,4,3),date(2026,6,3),date(2026,7,17),date(2026,12,4)])
    assert m.reviewed_days('20261204')==['20240403','20261204']
    with pytest.raises(ValueError,match='INPUT_CALENDAR'):m.reviewed_days('20261207')
