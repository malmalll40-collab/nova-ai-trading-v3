from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from forward_shadow import daily_archive as a
from forward_shadow import collector as c
from research_energy_pro.archive_stage_bridge import prepare

DAY='20261204'
NOW=datetime(2026,12,7,8,2,tzinfo=ZoneInfo('Asia/Seoul'))

def fixture():
    p={}
    for service,(kind,market) in c.SERVICES.items():
        if kind=='idx':
            row=dict(BAS_DD=DAY,IDX_NM='코스피' if market=='KOSPI' else '코스닥',CLSPRC_IDX='1000.10')
        else:
            row=dict(BAS_DD=DAY,MKT_NM=market,ISU_CD='000001' if market=='KOSPI' else '000002',TDD_CLSPRC='100',CMPPREVDD_PRC='0',TDD_OPNPRC='100',TDD_HGPRC='100',TDD_LWPRC='100',ACC_TRDVOL='100',ACC_TRDVAL='10000',MKTCAP='100000',LIST_SHRS='1000')
        p[service]=c.canonical(dict(OutBlock_1=[row]))
    packed,digest=a.encode(p)
    _,summary=c.convert(p,DAY,dict(KOSPI=1,KOSDAQ=1))
    return packed,digest,2,summary

def test_verified_archive_normalizes_without_provider():
    stocks,indices,digest=prepare(fixture(),DAY,NOW)
    assert len(stocks)==2 and len(indices)==2 and len(digest)==64
    assert {r['ISU_CD'] for r in stocks}=={'000001','000002'}
    assert all(r['ACC_TRDVOL']==100 for r in stocks)
    assert all(r['close']=='1000.10' for r in indices)

@pytest.mark.parametrize('case',['digest','count','response_hash','early'])
def test_bad_or_unpublished_archive_rejected(case):
    packed,digest,n,summary=fixture()
    now=NOW
    if case=='digest':digest='0'*64
    if case=='count':n+=1
    if case=='response_hash':summary['response_sha256']['stk_bydd_trd']='0'*64
    if case=='early':now=NOW.replace(hour=7,minute=59)
    with pytest.raises(ValueError):prepare((packed,digest,n,summary),DAY,now)

def test_auto_stage_disabled_and_busy_never_connect(monkeypatch):
    from research_energy_pro.archive_stage_bridge import after_collection
    import psycopg
    monkeypatch.setattr(psycopg,'connect',lambda *a,**k:pytest.fail('unexpected database connection'))
    report=dict(state='COMPLETE',latest_day=DAY,missing_days=[])
    monkeypatch.delenv('NOVA_ARCHIVE_STAGE_SYNC_ENABLED',raising=False)
    assert after_collection('fake',report,NOW,lambda:True)['state']=='DISABLED'
    monkeypatch.setenv('NOVA_ARCHIVE_STAGE_SYNC_ENABLED','1')
    assert after_collection('fake',report,NOW,lambda:False)['state']=='SKIPPED_BUSY'
    assert after_collection('fake',dict(report,state='PARTIAL'),NOW,lambda:True)['state']=='SKIPPED_INCOMPLETE_ARCHIVE'
    assert after_collection('fake',report,NOW,lambda:True,target_dsn='postgresql://owner@fixture.neon.tech/nova_research?sslmode=require')['state']=='TARGET_CONFIGURATION_BLOCKED'

def test_auto_stage_reuses_verified_archive_and_sanitizes_failure(monkeypatch):
    import psycopg
    from research_energy_pro import archive_stage_bridge as b
    from contextlib import contextmanager
    class Result:
        def __init__(self,value):self.value=value
        def fetchone(self):return self.value
    class Source:
        def execute(self,sql,args=()):
            if 'current_database' in sql:return Result(('neondb',))
            if 'SELECT body' in sql:
                assert args==(DAY,) and 'nova_krx_daily_v1.daily' in sql
                return Result(fixture())
            assert sql.startswith('SET ')
    calls=[]
    @contextmanager
    def connect(*a,**k):
        calls.append(a[0]);yield Source()
    monkeypatch.setattr(psycopg,'connect',connect)
    monkeypatch.setenv('NOVA_ARCHIVE_STAGE_SYNC_ENABLED','1')
    report=dict(state='COMPLETE',latest_day=DAY,missing_days=[])
    target='postgresql://nova_volume_collector@fixture.neon.tech/nova_research?sslmode=require'
    def append(db,day,prepared,Jsonb):
        assert day==DAY and len(prepared[0])==2
        return dict(state='EXISTING_READBACK_OK',stock_rows=2,index_rows=2)
    monkeypatch.setattr(b,'append',append)
    q=b.after_collection('source',report,NOW,lambda:True,target_dsn=target)
    assert q['state']=='EXISTING_READBACK_OK' and q['provider_calls']==0 and not q['prospective_receipt'] and calls==['source']
    def fail(*a):raise RuntimeError('private secret')
    monkeypatch.setattr(b,'append',fail)
    q=b.after_collection('source',report,NOW,lambda:True,target_dsn=target)
    assert q['state']=='STAGE_SYNC_UNAVAILABLE' and 'secret' not in str(q)

@pytest.mark.parametrize('missing',[False,True])
def test_already_attempted_slot_recovers_only_complete_official_archive(monkeypatch,missing):
    import psycopg
    from contextlib import contextmanager
    from research_energy_pro import archive_stage_bridge as b
    eligible=b.publication_scope(NOW)[1]
    assert eligible[-1]==DAY
    calls=[]
    class Result:
        def __init__(self,v):self.v=v
        def fetchone(self):return self.v
        def fetchall(self):return self.v
    class Source:
        def execute(self,sql,args=()):
            if 'current_database' in sql:return Result(('neondb',))
            if 'SELECT day FROM' in sql:
                assert args==(list(eligible),)
                return Result([(d,) for d in (eligible[:-1] if missing else eligible)])
            if 'SELECT body' in sql:
                assert not missing and args==(DAY,)
                return Result(fixture())
            assert sql.startswith('SET ')
    @contextmanager
    def connect(*a,**kw):
        assert a[0]=='source';yield Source()
    def append(db,day,prepared,Jsonb):
        calls.append(day)
        assert day==DAY and len(prepared[0])==2
        return dict(state='EXISTING_READBACK_OK',stock_rows=2,index_rows=2)
    monkeypatch.setattr(psycopg,'connect',connect)
    monkeypatch.setattr(b,'append',append)
    monkeypatch.setenv('NOVA_ARCHIVE_STAGE_SYNC_ENABLED','1')
    target='postgresql://nova_volume_collector@fixture.neon.tech/nova_research?sslmode=require'
    q=b.after_collection('source',dict(state='ALREADY_ATTEMPTED'),NOW,lambda:True,target_dsn=target)
    assert q['state']==('SKIPPED_INCOMPLETE_ARCHIVE' if missing else 'EXISTING_READBACK_OK')
    assert calls==([] if missing else [DAY])
    assert q['provider_calls']==0 and not q['orders_enabled']
