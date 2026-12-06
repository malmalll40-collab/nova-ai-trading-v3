from datetime import datetime
from market_sessions import KST
import nova_hybrid_archive_reconcile as r

def test_daily_hook_only_new_latest_archive_no_retry_or_scope_promotion(monkeypatch):
    now=datetime(2026,12,7,8,40,tzinfo=KST)
    monkeypatch.setattr(r,'publication_scope',lambda now:([],['20261203','20261204'],[]))
    calls=[]
    def run(dsn,day,now):
        calls.append(day)
        return dict(day='2026-12-04',observed=2,compared=1,exact_ohlc=1,exact_volume=0,volume_lower=1,reference_archive_verified=True,reference_state='VERIFIED',conflicts=[],rows=[{'symbol':'005930.KS'}])
    monkeypatch.setattr(r,'run',run)
    q=dict(added_days=['20261204'],latest_day='20261204')
    assert r.after_collection('fixture',dict(q,added_days=[]),now,lambda:True)['state']=='SKIPPED_NO_NEW_LATEST_ARCHIVE'
    assert r.after_collection('fixture',dict(q,added_days=['20261203']),now,lambda:True)['state']=='SKIPPED_NO_NEW_LATEST_ARCHIVE'
    assert r.after_collection('fixture',q,now,lambda:False)['state']=='SKIPPED_BUSY' and not calls
    p=r.after_collection('fixture',q,now,lambda:True)
    assert p['state']=='COMPARED' and calls==['20261204'] and p['exact_volume']==0
    assert not p['selection_authorized'] and not p['db_write'] and 'rows' not in p
    def fail(*args):raise RuntimeError('private detail')
    monkeypatch.setattr(r,'run',fail)
    assert r.after_collection('fixture',q,now,lambda:True)['state']=='RECONCILIATION_UNAVAILABLE'
    assert q==dict(added_days=['20261204'],latest_day='20261204')

def test_no_usable_observation_skips_reference_payload(monkeypatch):
    monkeypatch.setattr(r,'publication_scope',lambda now:([],['20261204'],[]))
    class Cur:
        def __init__(self):self.calls=0
        def execute(self,*args):self.calls+=1
        def fetchall(self):return []
    c=Cur()
    q=r.preview(c,'20261204',datetime(2026,12,7,8,40,tzinfo=KST))
    assert c.calls==1 and q['compared']==0 and q['reference_state']=='NO_USABLE_KIS_OBSERVATIONS'
    assert not q['reference_archive_verified']
