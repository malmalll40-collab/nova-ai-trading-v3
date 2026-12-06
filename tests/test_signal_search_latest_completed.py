from contextlib import nullcontext
from datetime import datetime,date
import nova_signal_search as s
import recommendation_freshness as f

def test_latest_completed_is_selectable_but_unpublished_signals_are_unknown(monkeypatch):
    class Cur:
        def __init__(self):self.connection=self;self.calls=[]
        def transaction(self):return nullcontext()
        def execute(self,sql,args=()):self.calls.append((sql,args))
        def fetchone(self):return (date(2026,12,3),)
    cur=Cur()
    monkeypatch.setattr(s,'tx',lambda dsn:nullcontext(cur))
    monkeypatch.setattr(s,'calendar',lambda cur,now:['20261202','20261203'])
    monkeypatch.setattr(f,'targets',lambda now:{'completed':'20261204','calendar_verified':True})
    q=s.search('fixture',('atr','pro','pps_atr'),'all','all','',1)
    assert q['day']=='20261204' and q['latest_published']=='20261203'
    assert q['status']=='INCOMPLETE' and q['rows']==[] and q['verified_days']==[]
    assert q['publication_pending_days']==['20261204'] and len(q['missing'])==3
    assert q['latest_price_preview_available_to_request'] is True
    assert not any('ANY(' in sql for sql,_ in cur.calls)
    old=s.lookup_window(['20261202','20261203'],'20261204','20261204',3)
    assert old==('20261204',['20261202','20261203','20261204'])
    assert s.lookup_window(['20261202','20261203'],'20261204','20261205',1)==('20261205',[])
    assert s.lookup_window(['20261202','20261203'],'20261204','20261203',1)==('20261203',['20261203'])
