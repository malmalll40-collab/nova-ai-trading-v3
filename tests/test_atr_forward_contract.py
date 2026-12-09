from datetime import date,datetime
import numpy as np
import pandas as pd
import pytest
import nova_atr_forward_contract as m
from krx_publication import KST

def test_panel_fixed_disjoint_history_and_policy():
    codes=[str(i).zfill(6) for i in range(500)]
    assert len(m.panel(codes))==400 and m.panel(codes)==m.panel(reversed(codes))
    with pytest.raises(ValueError):m.panel(codes[:399])
    assert m.POLICY_SHA==m.digest(m.POLICY) and not m.POLICY['signal_authorized']
    with pytest.raises(ValueError,match='PANEL'):m.verify_panel('KOSPI',m.panel(codes))

def test_prefix_candidate_uses_no_next_open(monkeypatch):
    n=147;g=pd.DataFrame(dict(day=[str(i) for i in range(n)],open=[100.]*n,high=[102.]*n,low=[98.]*n,close=[100.]*n,vol=[100.]*n))
    g.loc[145,['open','low','close']]=[90,89,91]
    g.loc[146,['open','low','close']]=[91,90,93]
    atr=np.full(n,5.);rsi=np.full(n,50.);rsi[145]=30;rsi[146]=40
    monkeypatch.setattr(m,'features',lambda g:(atr[:len(g)],rsi[:len(g)],np.ones(len(g)),np.ones(len(g))))
    # First bullish confirmation occurs on the touch bar only if previous close is exceeded.
    assert m.candidates(g.iloc[:146],144)==[]
    q=m.candidates(g,144)
    assert [r['rule'] for r in q]==['R1_RET20'] and q[0]['target']==115 and q[0]['new_stop']==85

def test_publication_and_late_block(monkeypatch):
    days=[date(2026,12,d) for d in (10,11,14)]
    op=datetime(2026,12,11,9,tzinfo=KST)
    codes=[str(i).zfill(6) for i in range(400)]
    monkeypatch.setattr(m,'verify_panel',lambda market,codes:None)
    with pytest.raises(ValueError,match='LATE_OR_UNPUBLISHED'):m.observe(pd.DataFrame(),days,op,op,'KOSPI',codes,'a'*64)
    with pytest.raises(ValueError,match='LATE_OR_UNPUBLISHED'):m.observe(pd.DataFrame(),days,op.replace(hour=7),op,'KOSPI',codes,'a'*64)

def test_settle_uses_stop_first_and_cancel_gap():
    r=dict(rule='R1_RET20',market='KOSPI',code='000001',anchor='20261210',signal_day='20261211',expected_entry_day='20261214',expected_open_at='2026-12-14T09:00:00+09:00',observed_at='2026-12-14T08:30:00+09:00',policy_sha256=m.POLICY_SHA,original_stop=90.,new_stop=85.,atr=5.,target=115.)
    r['id']=m.digest({k:r[k] for k in ('market','code','anchor','rule','policy_sha256')})
    r['receipt_sha256']=m.receipt_hash(r)
    def row(day,o,h,l,c,d):return dict(day=day,code='000001',open=o,high=h,low=l,close=c,delta=d,shares=10,cap=c*10,vol=100)
    days=['20261211','20261214']
    g=pd.DataFrame([row(days[0],91,95,90,94,1),row(days[1],94,120,84,100,6)])
    assert m.settle(r,g,days)['state']=='STOP'
    g.loc[1,['open','low']]=[84,83]
    assert m.settle(r,g,days)['state']=='CANCEL_GAP'
    r['observed_at']='2026-12-14T09:00:00+09:00'
    with pytest.raises(ValueError,match='RECEIPT_CONTENT'):m.settle(r,g,days)
    r['receipt_sha256']=m.receipt_hash(r)
    with pytest.raises(ValueError,match='LATE_RECEIPT'):m.settle(r,g,days)


def test_first_anchor_day_cannot_generate_rebound_without_subsequent_bar(monkeypatch):
    g=pd.DataFrame(dict(day=[str(i) for i in range(145)],open=[100.]*145,high=[102.]*145,low=[98.]*145,close=[100.]*145,vol=[100.]*145))
    monkeypatch.setattr(m,'features',lambda g:(np.full(len(g),5.),np.full(len(g),50.),np.ones(len(g)),np.ones(len(g))))
    assert m.candidates(g,144)==[]
