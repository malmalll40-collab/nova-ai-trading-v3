from collections import defaultdict
import pandas as pd
import numpy as np
import nova_rebound_entry_research as m

def test_prior_index_gate_excludes_current_bar():
    days=pd.bdate_range('2024-01-01',periods=70).strftime('%Y%m%d').tolist()
    index=pd.DataFrame([dict(day=d,market=market,close=100.+i) for market in m.MARKETS for i,d in enumerate(days)])
    q=m.market_states(index,days)
    assert q['KOSPI'][days[-1]]=='B'
    index.loc[index.day.eq(days[-1]),'close']=1.
    assert m.market_states(index,days)==q

def test_segments_split_gap_and_price_chain():
    days=pd.bdate_range('2024-01-01',periods=6).strftime('%Y%m%d').tolist()
    f=pd.DataFrame([dict(day=days[i],code='000001',close=100,delta=0,open=100,high=101,low=99,vol=100,turnover=10000,shares=10,cap=1000) for i in (0,1,3,4,5)])
    f.loc[f.day.eq(days[5]),'delta']=1
    assert [len(g) for g in m.segments(f,days)]==[2,2,1]

def test_matched_opportunities_and_nonoverlap(monkeypatch):
    days=pd.bdate_range('2024-01-01',periods=20).strftime('%Y%m%d').tolist()
    g=pd.DataFrame(dict(day=days,code=['000001']*20,open=[100.]*20,close=[105.]*20,low=[99.]*20))
    monkeypatch.setattr(m,'WARMUP',1)
    monkeypatch.setattr(m,'entry_condition',lambda g:np.ones(len(g),dtype=bool))
    states={d:('B' if i%2==0 else 'R') for i,d in enumerate(days)}
    q=defaultdict(m.empty);used=set();m.replay_segment(g,states,q,used)
    b,r,c=[q[(k,'all')] for k in m.METHODS]
    assert b['eligible']==r['eligible']==c['eligible']==15
    assert b['signals']+r['signals']==c['signals']==15
    assert c['entries']==3 and c['captured']==15 and c['wins']==3
    assert c['stress_sum']<c['net_sum'] and used=={'000001'}
