"""One-day early pilot request gate. No independent session proof or automatic execution."""
from datetime import datetime,date,time
from nova_early_kis_daily import KST,plan,PATH,TR
PILOT_DAY=date(2026,12,7)

def allowed(params,now,schedule):
    try:
        if now.utcoffset() is None or now.astimezone(KST).date()!=PILOT_DAY:return False
        if schedule.get('day')!=PILOT_DAY.isoformat() or schedule.get('status')!='CLOSED' or schedule.get('calendar_verified') is not True:return False
        if not schedule.get('open_kst') or not schedule.get('close_kst'):return False
        p=plan(now,PILOT_DAY,time.fromisoformat(schedule['close_kst']),True)
        return type(params) is dict and any(params==q['params'] for q in p['requests'])
    except (ValueError,TypeError,AttributeError,KeyError):return False

def current_request_allowed(params):
    try:
        from market_sessions import krx_session
        now=datetime.now(KST)
        if now.date()!=PILOT_DAY:return False
        return allowed(params,now,krx_session(now))
    except Exception:return False

def self_test():
    from nova_v579_admission import valid_request,ResearchHistoryClient,ResearchBlocked
    from unittest.mock import patch
    from types import SimpleNamespace
    from contextlib import contextmanager
    d=PILOT_DAY;now=datetime.combine(d,time(16),KST)
    s=dict(day=d.isoformat(),status='CLOSED',calendar_verified=True,open_kst='09:00',close_kst='15:30')
    p=plan(now,d,time(15,30),True)['requests'][0]['params']
    assert allowed(p,now,s) and not valid_request(PATH,TR,p)
    for q in [dict(p,FID_INPUT_ISCD='000001'),dict(p,FID_INPUT_DATE_1='20261206'),dict(p,FID_ORG_ADJ_PRC='0'),dict(p,FID_COND_MRKT_DIV_CODE='UN'),dict(p,extra='x')]:
        assert not allowed(q,now,s)
    for t in [time(15,59),time(16,20),time(20,29),time(20,50)]:
        assert not allowed(p,datetime.combine(d,t,KST),s)
    assert allowed(p,datetime.combine(d,time(20,30),KST),s)
    assert not allowed(p,now,dict(s,close_kst='16:30'))
    assert not allowed(p,now,dict(s,calendar_verified=False))
    assert not allowed(p,now,dict(s,open_kst=None))
    calls=[]
    class Session:
        def get(self,url,**kwargs):
            calls.append((url,kwargs))
            return SimpleNamespace(status_code=200,json=lambda:{'rt_cd':'0'})
    class Telemetry:
        @contextmanager
        def research_attempt(self,proof):
            if proof!='accepted':raise ResearchBlocked('ACCOUNT_QUOTA_UNVERIFIED')
            yield
        def failure(self):pass
    kis=SimpleNamespace(BASE='https://example.invalid',key='fake',secret='fake',token='fake',session=Session())
    client=ResearchHistoryClient(kis,Telemetry(),lambda:'accepted')
    with patch(__name__+'.current_request_allowed',return_value=True):
        # When module is run as __main__, patch the imported name too.
        with patch('nova_early_kis_transport.current_request_allowed',return_value=True):
            assert client.get_early_raw(p)=={'rt_cd':'0'}
            assert len(calls)==1 and calls[0][1]['allow_redirects'] is False and calls[0][1]['timeout']==3.0
            try:ResearchHistoryClient(kis,Telemetry()).get_early_raw(p)
            except ResearchBlocked:pass
            else:raise AssertionError('no quota proof')
    with patch('nova_early_kis_transport.current_request_allowed',side_effect=[True,False]):
        try:client.get_early_raw(p)
        except ResearchBlocked:pass
        else:raise AssertionError('expired window')
    assert len(calls)==1
    print('EARLY_RAW_TRANSPORT_SYNTHETIC_OK')
if __name__=='__main__':self_test()
