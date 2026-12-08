from datetime import datetime
from zoneinfo import ZoneInfo
import copy
import pytest
from forward_shadow import etf_daily as e
from forward_shadow import etf_daily_oidc as oidc
DAY='20261126'
def row(code='000001'):
    return dict(BAS_DD=DAY,ISU_CD=code,ISU_NM='ETF test',TDD_CLSPRC='100',CMPPREVDD_PRC='1',TDD_OPNPRC='99',TDD_HGPRC='102',TDD_LWPRC='98',ACC_TRDVOL='100',ACC_TRDVAL='10000',MKTCAP='100000',INVSTASST_NETASST_TOTAMT='100000',LIST_SHRS='1000',NAV='100.25',IDX_IND_NM='index',OBJ_STKPRC_IDX='100.5',CMPPREVDD_IDX='1',FLUC_RT='1',FLUC_RT_IDX='1')
def test_valid_and_unknown_nav():
    p={'OutBlock_1':[row(),dict(row('000002'),NAV='-',OBJ_STKPRC_IDX='-')]}
    s=e.validate(p,DAY,2);assert s['rows']==2 and s['positive_nav']==1 and s['positive_named_index']==1
    assert not s['inventory_verified'] and not s['training_ready']
    b,h=e.encode(p);assert e.verify(b,h,DAY,2)==s
    with pytest.raises(ValueError,match='ETF_HASH'):e.verify(b,'0'*64,DAY,2)
def test_reject_bad_payloads():
    for bad in (dict(row(),BAS_DD='20261127'),dict(row(),TDD_HGPRC='97'),dict(row(),LIST_SHRS='999'),dict(row(),NAV='NaN'),dict(row(),ACC_TRDVOL='-1'),dict(row(),ISU_CD='bad')):
        with pytest.raises(ValueError):e.validate({'OutBlock_1':[bad]},DAY,1)
    with pytest.raises(ValueError,match='ETF_CODE'):e.validate({'OutBlock_1':[row(),row()]},DAY,2)
    with pytest.raises(ValueError,match='ETF_COUNT'):e.validate({'OutBlock_1':[row()]},DAY,100)
def test_no_stock_mutation_and_no_early_calls(monkeypatch):
    def forbidden(*a,**k):raise AssertionError('unexpected database or provider call')
    monkeypatch.setattr(e.stock,'tx',forbidden)
    for at in ((5,20),(7,7),(7,8),(7,22)):
        q=e.run('dsn','key','identity',datetime(2026,12,at[0],at[1],tzinfo=ZoneInfo('Asia/Seoul')),forbidden,request=forbidden)
        assert q['state']=='OUTSIDE_WINDOW' and q['provider_calls_attempted']==0
    for hour,minute in ((8,45),(8,50),(11,35),(20,10)):
        q=e.run('dsn','key','identity',datetime(2026,12,7,hour,minute,tzinfo=ZoneInfo('Asia/Seoul')),lambda:False,request=forbidden)
        assert q['state']=='ADMISSION_DEFERRED' and q['provider_calls_attempted']==0
    q=e.run('dsn','key','identity',datetime(2026,12,7,8,44,tzinfo=ZoneInfo('Asia/Seoul')),forbidden,request=forbidden)
    assert q['state']=='OUTSIDE_WINDOW' and q['provider_calls_attempted']==0
    assert set(e.c.SERVICES)=={'stk_bydd_trd','ksq_bydd_trd','kospi_dd_trd','kosdaq_dd_trd'}
def test_plan_and_auth():
    assert e.plan(['20261126','20261127'],{'20261126':1191})==['20261127']
    with pytest.raises(ValueError):e.plan(['20261126'],{'20261127':1})
    claims={**oidc.EXPECTED,'event_name':'workflow_dispatch','iss':oidc.ISSUER,'aud':oidc.AUDIENCE,'jti':'fresh'}
    assert oidc.identity(claims)
    scheduled=dict(claims,event_name='schedule',iat=int(datetime(2026,12,7,20,10,tzinfo=ZoneInfo('Asia/Seoul')).timestamp()))
    assert oidc.identity(scheduled)
    for hour,minute in ((8,50),(9,5),(11,35),(12,5)):
        at=datetime(2026,12,7,hour,minute,tzinfo=ZoneInfo('Asia/Seoul'))
        assert oidc.identity(dict(scheduled,iat=int(at.timestamp())))
    for day,hour,minute in ((6,8,50),(7,7,59),(7,10,30),(8,8,50)):
        at=datetime(2026,12,day,hour,minute,tzinfo=ZoneInfo('Asia/Seoul'))
        assert not oidc.identity(dict(scheduled,iat=int(at.timestamp())))
    assert oidc.identity(dict(scheduled,iat=scheduled['iat']+86400))
    assert oidc.identity(dict(scheduled,iat=scheduled['iat']+2*86400))
    assert oidc.identity(dict(scheduled,iat=scheduled['iat']+3*86400))
    assert not oidc.identity(dict(scheduled,iat=scheduled['iat']+5*86400))
    for hour,minute,allowed in ((8,49,False),(8,50,True),(11,35,True),(20,10,True),(22,0,False)):
        at=datetime(2026,12,10,hour,minute,tzinfo=ZoneInfo('Asia/Seoul'))
        assert oidc.identity(dict(scheduled,iat=int(at.timestamp()))) is allowed
    assert not oidc.identity(dict(scheduled,iat=scheduled['iat']+7200))
    for changes in ({'event_name':'schedule'},{'ref':'refs/heads/other'},{'workflow_ref':'wrong'},{'aud':'wrong'}):
        assert not oidc.identity({**claims,**changes})

def test_fixed_catchup_dispatch_is_explicit_and_no_pilot_fallback(monkeypatch):
    from forward_shadow import etf_catchup
    seen=[]
    def run(dsn,key,identity,admit):
        seen.append((dsn,key,identity,admit))
        return dict(state='FIXED_SCOPE_COMPLETE',provider_calls_attempted=0)
    monkeypatch.setattr(etf_catchup,'run',run)
    z=ZoneInfo('Asia/Seoul')
    for day in (7,10):
        assert e.catchup_dispatch(datetime(2026,12,day,20,tzinfo=z),'test',{}) is None
    for day in (8,9):
        now=datetime(2026,12,day,20,tzinfo=z)
        q=e.catchup_dispatch(now,'test',{})
        assert q['reason']=='CATCHUP_DISABLED' and q['provider_calls_attempted']==0
        q=e.catchup_dispatch(now,'test',dict(NOVA_ETF_FIXED_CATCHUP_ENABLED='1',DATABASE_URL='fixture',KRX_API_KEY='fixture'))
        assert q['state']=='FIXED_SCOPE_COMPLETE'
    assert len(seen)==2


def test_continuous_disabled_by_default_no_db_or_provider(monkeypatch):
    def forbidden(*a,**k):raise AssertionError('unexpected DB or provider call')
    monkeypatch.setattr(e.stock,'tx',forbidden)
    now=datetime(2026,12,10,8,50,tzinfo=ZoneInfo('Asia/Seoul'))
    q=e.run('dsn','key','identity',now,forbidden,request=forbidden)
    assert q['state']=='CONTINUOUS_DISABLED' and q['provider_calls_attempted']==0

def test_continuous_prefix_guard_and_latest_archive_readback(monkeypatch):
    from forward_shadow import etf_catchup as b
    days=list(b.DAYS)+['20261204','20261207']
    saved=dict.fromkeys(b.DAYS,1191)
    class Cursor:
        def __init__(self,failed=False,latest=None):self.calls=[];self.failed=failed;self.latest=latest
        def execute(self,sql,args):self.calls.append(sql)
        def fetchone(self):
            sql=self.calls[-1]
            if 'SELECT 1' in sql:return (1,) if self.failed else None
            if 'state,target_day,error' in sql:return ('STORED',b.DAYS[0],None)
            return self.latest
        def fetchall(self):return ['fixture']
    c=Cursor()
    assert e.continuous_admission(c,days,{})=='CONTINUOUS_PREFIX_INCOMPLETE' and not c.calls
    assert e.continuous_admission(c,days,{**saved,'20261207':1191})=='CONTINUOUS_PREFIX_INCOMPLETE'
    assert e.continuous_admission(Cursor(failed=True),days,saved)=='CONTINUOUS_CATCHUP_FAILED'
    monkeypatch.setattr(b,'verified_prefix',lambda *a:(list(b.DAYS),1191))
    assert e.continuous_admission(Cursor(),days,saved) is None
    newer={**saved,'20261204':1192}
    assert e.continuous_admission(Cursor(),days,newer)=='CONTINUOUS_PREFIX_UNVERIFIED'
    meta=dict(day='20261204',rows=1192)
    monkeypatch.setattr(e,'verify',lambda *a:meta)
    assert e.continuous_admission(Cursor(latest=(b'fixture','digest',1192,1191,meta)),days,newer) is None
    assert e.continuous_admission(Cursor(latest=(b'fixture','digest',1192,1190,meta)),days,newer)=='CONTINUOUS_PREFIX_UNVERIFIED'

def test_recovery_dispatch_requires_both_flags_and_exact_evening(monkeypatch):
    from forward_shadow import etf_catchup as b
    seen=[]
    def run(*args,**kwargs):
        seen.append(kwargs)
        return dict(state='FIXED_SCOPE_COMPLETE',provider_calls_attempted=0)
    monkeypatch.setattr(b,'run',run)
    z=ZoneInfo('Asia/Seoul')
    now=datetime(2026,12,10,20,10,tzinfo=z)
    assert e.catchup_dispatch(now,'test',{'NOVA_ETF_FIXED_CATCHUP_ENABLED':'1'}) is None
    env={'NOVA_ETF_PREFIX_RECOVERY_ENABLED':'1'}
    q=e.catchup_dispatch(now,'test',env)
    assert q['reason']=='CATCHUP_DISABLED' and q['provider_calls_attempted']==0 and not seen
    env['NOVA_ETF_FIXED_CATCHUP_ENABLED']='1'
    assert e.catchup_dispatch(now.replace(hour=9),'test',env) is None
    assert e.catchup_dispatch(now.replace(day=11),'test',env) is None
    assert e.catchup_dispatch(now,'test',env)['recovery_slot'] is True
    assert seen==[{'recovery':True}]
