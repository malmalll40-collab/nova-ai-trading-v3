from datetime import datetime
import pytest
from forward_shadow import etf_catchup as b,etf_daily as e

def payload(day,conflict=False):
    rows=[]
    for i in range(e.BASE_COUNT):
        label,value=('코스피 200','100') if i<2 else ('코스닥 150','200') if i<4 else ('기타','1')
        if conflict and i==1:value='101'
        rows.append(dict(BAS_DD=day,ISU_CD=f'{i:06d}',ISU_NM='synthetic test ETF',
            TDD_CLSPRC='100',CMPPREVDD_PRC='1',TDD_OPNPRC='99',TDD_HGPRC='102',
            TDD_LWPRC='98',ACC_TRDVOL='100',ACC_TRDVAL='10000',MKTCAP='100000',
            INVSTASST_NETASST_TOTAMT='100000',LIST_SHRS='1000',NAV='100.25',
            IDX_IND_NM=label,OBJ_STKPRC_IDX=value,CMPPREVDD_IDX='1',FLUC_RT='1',FLUC_RT_IDX='1'))
    return {'OutBlock_1':rows}

def archive(day,prior=e.BASE_COUNT,conflict=False):
    p=payload(day,conflict);s=e.validate(p,day,prior);packed,h=e.encode(p)
    return day,packed,h,s['rows'],prior,s

PILOT=('STORED',b.DAYS[0],None)
NOW=datetime(2026,12,8,20,10,tzinfo=e.stock.KST)

def test_plan_requires_exact_pilot_and_full_verified_prefix():
    rows=[archive(b.DAYS[0])]
    assert b.plan(PILOT,rows)['targets']==list(b.DAYS[1:4])
    assert b.plan(PILOT,[archive(d) for d in b.DAYS[:4]])['targets']==list(b.DAYS[4:])
    assert b.plan(PILOT,[archive(d) for d in b.DAYS])['targets']==[]
    for bad_pilot,bad_rows in [(None,rows),(('FAILED',b.DAYS[0],None),rows),
      (PILOT,[]),(PILOT,[archive(b.DAYS[1])]),
      (PILOT,rows+[archive(b.DAYS[2])]),(PILOT,[archive(b.DAYS[0],prior=1192)]),
      (PILOT,[archive(b.DAYS[0],conflict=True)])]:
        with pytest.raises(ValueError):b.plan(bad_pilot,bad_rows)
    r=list(rows[0]);r[2]='0'*64
    with pytest.raises(ValueError):b.plan(PILOT,[tuple(r)])
    r=list(rows[0]);r[5]=dict(r[5],traded=0)
    with pytest.raises(ValueError):b.plan(PILOT,[tuple(r)])

class FakeStore:
    def __init__(self,rows=None,reason=None):
        self.rows=rows or [archive(b.DAYS[0])]
        self.reason=reason;self.claimed=False;self.finished=None
    def claim(self,now,identity):
        if self.reason:return None,self.reason
        if self.claimed:return None,'HELD_OR_ALREADY_ATTEMPTED'
        self.claimed=True
        return b.plan(PILOT,self.rows),None
    def clear(self,day):return True
    def store(self,session_day,target,packed,h,prior,summary):
        self.rows.append((target,packed,h,summary['rows'],prior,summary))
    def finish(self,day,error,failed):self.finished=(error,failed)

def invoke(store,request,**kwargs):
    return b.run('synthetic-dsn','synthetic-key','test-identity',kwargs.pop('admit',lambda:True),
                 backend=store,clock=kwargs.pop('clock',lambda:NOW),request=request,pause=lambda _:None,**kwargs)

def test_bounded_success_and_duplicate_guard():
    store=FakeStore();calls=[]
    def request(s,key,day):calls.append(day);return payload(day)
    q=invoke(store,request)
    assert q['provider_calls_attempted']==3 and calls==list(b.DAYS[1:4])
    assert q['added_days']==calls and store.finished==(None,None)
    assert not q['activation_authorized'] and not q['orders_enabled']
    q=invoke(store,request)
    assert q['provider_calls_attempted']==0 and len(calls)==3

def test_no_pilot_no_calls_and_stop_after_failure():
    calls=[]
    def request(s,key,day):calls.append(day);return payload(day,True)
    q=invoke(FakeStore(reason='PILOT_NOT_CONFIRMED'),request)
    assert q['provider_calls_attempted']==0 and not calls
    store=FakeStore();q=invoke(store,request)
    assert q['state']=='FAILED' and q['provider_calls_attempted']==1
    assert q['added_days']==[] and store.finished[1]==b.DAYS[1]
    assert invoke(store,request)['provider_calls_attempted']==0 and len(calls)==1

def test_window_and_admission():
    def forbidden(*args):raise AssertionError('unexpected request')
    for day,h in [(7,20),(8,19),(8,22),(10,20)]:
        q=invoke(FakeStore(),forbidden,clock=lambda:datetime(2026,12,day,h,tzinfo=e.stock.KST))
        assert q['reason']=='OUTSIDE_WINDOW' and q['provider_calls_attempted']==0
    q=invoke(FakeStore(),forbidden,admit=lambda:False)
    assert q['reason']=='ADMISSION_DEFERRED' and q['provider_calls_attempted']==0
    store=FakeStore();store.clear=lambda _:False
    q=invoke(store,forbidden)
    assert q['state']=='FAILED' and q['provider_calls_attempted']==0


def test_max_etf_handoff_waits_and_preserves_verified_prefix():
    from nova_aae_max_etf_handoff import plan
    assert plan(None,[],[],set())[1]['state']=='WAIT_FOR_PILOT'
    a=(*archive(b.DAYS[0]),NOW);c=(*archive(b.DAYS[1]),NOW)
    pending,q=plan(PILOT,[a,c],[a],set(b.DAYS))
    assert pending==[c] and q['pending_days']==[b.DAYS[1]]
    assert plan(PILOT,[a,c],[a,c],set(b.DAYS))[0]==[]
    assert not q['orders_enabled']

def test_max_etf_handoff_rejects_conflict_gap_and_unverified_pilot():
    from nova_aae_max_etf_handoff import plan
    a=(*archive(b.DAYS[0]),NOW);c=(*archive(b.DAYS[1]),NOW)
    for pilot,src,dst,stock in [(None,[a],[],set(b.DAYS)),(PILOT,[c],[],set(b.DAYS)),
        (PILOT,[a,c],[c],set(b.DAYS)),(PILOT,[a],[a[:-1]+(datetime(2026,12,9,20,tzinfo=e.stock.KST),)],set(b.DAYS)),
        (PILOT,[a],[],set()),(PILOT,[(*archive(b.DAYS[0],conflict=True),NOW)],[],set(b.DAYS)),
        (PILOT,[a,c],[a,a],set(b.DAYS))]:
        with pytest.raises(ValueError):plan(pilot,src,dst,stock)

def test_explicit_recovery_slot_bounded_and_no_implicit_extension():
    recovery_now=datetime(2026,12,10,20,10,tzinfo=e.stock.KST)
    store=FakeStore(rows=[archive(d) for d in b.DAYS[:4]])
    calls=[]
    def request(s,key,day):calls.append(day);return payload(day)
    q=invoke(store,request,clock=lambda:recovery_now)
    assert q['reason']=='OUTSIDE_WINDOW' and not calls
    q=invoke(store,request,clock=lambda:recovery_now,recovery=True)
    assert q['provider_calls_attempted']==2 and calls==list(b.DAYS[4:])
    assert not q['orders_enabled'] and not q['activation_authorized']
    assert invoke(store,request,clock=lambda:recovery_now,recovery=True)['provider_calls_attempted']==0
    assert not b.window(NOW,recovery=True)
    assert not b.window(datetime(2026,12,10,22,tzinfo=e.stock.KST),recovery=True)

def test_rolling_recovery_verifies_prefix_and_limits_batch():
    days=list(b.DAYS)+['20261204','20261207','20261208','20261209','20261210','20261211']
    rows=[archive(day) for day in days]
    assert b.rolling_plan(PILOT,rows[:1],days)['targets']==days[1:4]
    assert b.rolling_plan(PILOT,rows[:5],days)['targets']==days[5:8]
    assert b.rolling_plan(PILOT,rows,days)['targets']==[]
    with pytest.raises(ValueError):b.rolling_plan(PILOT,rows[:2]+rows[3:],days)
    with pytest.raises(ValueError):b.rolling_plan(PILOT,rows,days[:-1])
    with pytest.raises(OSError):b.rolling_plan(PILOT,rows[:-1]+[(days[-1],b'bad',*rows[-1][2:])],days)

def test_rolling_session_boundaries():
    at=datetime(2026,12,14,11,35,tzinfo=e.stock.KST)
    assert b.window(at,rolling=True)
    for early in [at.replace(day=13),at.replace(day=25),at.replace(hour=8),at.replace(hour=22),at.replace(day=31)]:
        assert not b.window(early,rolling=True)
    assert not b.window(at,recovery=True)
