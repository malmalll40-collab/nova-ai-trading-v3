"""Bounded pilot runner; not a production entry point. Mandatory durable claim/store
callbacks must be connected and reviewed before use. No scheduling or activation."""
from datetime import datetime,time
import json
from nova_early_kis_daily import KST,plan,observation,require
from nova_early_kis_transport import PILOT_DAY
from nova_v579_admission import ResearchBlocked

def run(client,*,available,claim,store,now=None,schedule=None,pause=None):
    # Runtime callers must use the production clock and reviewed calendar.
    if now is None:now=lambda:datetime.now(KST)
    if schedule is None:
        from market_sessions import krx_session
        schedule=krx_session
    if pause is None:
        from time import sleep
        pause=sleep
    moment=now().astimezone(KST)
    report=dict(state='BLOCKED_RESEARCH_ONLY',attempted=0,stored=0,activation_authorized=False,orders_enabled=False,external_timestamp_verified=False)
    if moment.date()!=PILOT_DAY:return dict(report,reason='PILOT_DATE')
    s=schedule(moment)
    if s.get('day')!=PILOT_DAY.isoformat() or s.get('status')!='CLOSED' or s.get('calendar_verified') is not True or not s.get('close_kst') or not s.get('open_kst'):
        return dict(report,reason='SESSION_UNAVAILABLE')
    p=plan(moment,PILOT_DAY,time.fromisoformat(s['close_kst']),True)
    if not p['requests']:return dict(report,reason='OUTSIDE_WINDOW')
    slot=p['slot'];day=PILOT_DAY.strftime('%Y%m%d')
    if available() is not True:return dict(report,reason='ADMISSION_UNAVAILABLE')
    if claim(slot) is not True:return dict(report,reason='SLOT_ALREADY_CLAIMED_OR_UNAVAILABLE')
    # Never release/retry an uncertain slot. A claim persists even on first failure.
    for i,q in enumerate(p['requests']):
        if i:pause(2.1)
        if available() is not True:return dict(report,reason='ADMISSION_UNAVAILABLE')
        try:
            report['attempted']+=1
            raw=client.get_early_raw(q['params'])
            obs=observation(raw,day,q['code'],now(),datetime.fromisoformat(slot))
            raw_text=json.dumps(raw,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
            require(len(raw_text.encode())<=65536,'response size')
            if store(slot,q['code'],raw_text,obs) is not True:return dict(report,reason='STORE_UNVERIFIED')
            report['stored']+=1
        except ResearchBlocked:return dict(report,reason='RESEARCH_REQUEST_BLOCKED')
        except Exception:return dict(report,reason='OBSERVATION_OR_STORE_FAILED')
    return dict(report,state='PILOT_SAMPLE_STORED_RESEARCH_ONLY',reason=None)
def self_test():
    from datetime import timedelta
    from nova_early_kis_daily import PANEL
    m=datetime.combine(PILOT_DAY,time(16),KST)
    sched=lambda _:dict(day=PILOT_DAY.isoformat(),status='CLOSED',calendar_verified=True,open_kst='09:00',close_kst='15:30')
    class Client:
        def __init__(self):self.calls=[]
        def get_early_raw(self,p):
            self.calls.append(p['FID_INPUT_ISCD'])
            return {'rt_cd':'0','output2':[dict(stck_bsop_date='20261207',stck_oprc='100',stck_hgpr='110',stck_lwpr='90',stck_clpr='105',acml_vol='1000',acml_tr_pbmn='100000')]}
    client=Client();seen=set();stored=[]
    def claim(slot):
        if slot in seen:return False
        seen.add(slot);return True
    def store(slot,code,raw,obs):
        stored.append((slot,code,obs));return True
    kw=dict(available=lambda:True,claim=claim,store=store,now=lambda:m,schedule=sched,pause=lambda _:None)
    q=run(client,**kw);assert q['stored']==4 and client.calls==list(PANEL) and not q['activation_authorized']
    q=run(client,**kw);assert q['attempted']==0 and len(client.calls)==4
    seen.clear();client.calls.clear()
    q=run(client,**dict(kw,available=lambda:False));assert q['attempted']==0 and not seen
    q=run(client,**dict(kw,store=lambda *a:False));assert q['attempted']==1 and q['stored']==0
    q=run(client,**kw);assert q['attempted']==0 and len(client.calls)==1
    q=run(client,**dict(kw,now=lambda:m-timedelta(minutes=1)));assert q['attempted']==0
    print('EARLY_KIS_BOUNDED_RUNNER_SYNTHETIC_OK')
if __name__=='__main__':self_test()
