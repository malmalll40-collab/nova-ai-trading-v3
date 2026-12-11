from datetime import datetime
import pandas as pd
import pytest
import nova_unified_signal_forward as f

DAYS=['20261214','20261215','20261216','20261217','20261218','20261221']
ROWS=[('core_pps_up','000001',True),('core_pps_up','000002',False)]
KEY=b'a'*32
SHA='a'*64
OP=datetime.fromisoformat('2026-12-15T09:00:00+09:00')
CREATED=datetime.fromisoformat('2026-12-15T08:30:00+09:00')

def receipt():
    return f.commitment(ROWS,DAYS[0],DAYS[1],OP.isoformat(),SHA,KEY,42)

def test_commitment_tampering_and_run_id():
    q=receipt()
    assert f.verify(q,ROWS,KEY,DAYS,CREATED,SHA,OP,42)
    with pytest.raises(ValueError,match='COMMITMENT'):
        f.verify(q,[(ROWS[0][0],ROWS[0][1],False),ROWS[1]],KEY,DAYS,CREATED,SHA,OP,42)
    with pytest.raises(ValueError,match='COMMITMENT'):
        f.verify(q,ROWS,KEY,DAYS,CREATED,SHA,OP,43)

def test_late_and_wrong_next_session():
    with pytest.raises(ValueError,match='PREOPEN'):
        f.verify(receipt(),ROWS,KEY,DAYS,OP,SHA,OP,42)
    with pytest.raises(ValueError,match='NEXT_SESSION'):
        f.verify(receipt(),ROWS,KEY,[DAYS[0],*DAYS[2:]],CREATED,SHA,OP,42)

def test_pending_never_consumes_outcomes():
    z=f.review_committed(receipt(),ROWS,KEY,DAYS,CREATED,SHA,OP,42,None,DAYS[4])
    assert z['state']=='PENDING_MATURITY' and z['adoption']=='HOLD'

def test_unknown_no_substitution_and_common_baseline():
    data=[]
    for i,d in enumerate(DAYS):
        data.append(dict(market='KOSPI',BAS_DD=d,ISU_CD='000001',TDD_CLSPRC=100+i,CMPPREVDD_PRC=1,TDD_OPNPRC=100+i,TDD_HGPRC=102+i,TDD_LWPRC=99+i,ACC_TRDVOL=100,ACC_TRDVAL=10000,LIST_SHRS=1000,MKTCAP=(100+i)*1000))
    z=f.review_committed(receipt(),ROWS,KEY,DAYS,CREATED,SHA,OP,42,pd.DataFrame(data),DAYS[-1])
    a=z['results']['core_pps_up_baseline'];b=z['results']['core_pps_up_candidate']
    assert (a['known'],a['unknown'],b['known'],b['unknown'])==(1,1,1,0)
    assert a['conservative']<0 and b['stress_mean']>0
    assert not z['independent_performance_verified'] and z['adoption']=='HOLD'

def test_duplicate_members_and_mixed_regimes():
    with pytest.raises(ValueError,match='DUPLICATE'):
        f.check_rows([ROWS[0],ROWS[0]])
    with pytest.raises(ValueError,match='REGIME'):
        f.check_rows([ROWS[0],('relative_turn_down','000002',False)])

def test_capture_rows_actual_feature_pipeline(monkeypatch):
    # Synthetic 400+400 cohort, real feature/eligibility/peer-rank equations.
    # Only the historical universe digest is bypassed for these fake symbols.
    import numpy as np
    dates=pd.bdate_range(end='20261215',periods=160).strftime('%Y%m%d').tolist()
    n=len(dates);frames=[];indices=[]
    for j,m in enumerate(('KOSPI','KOSDAQ')):
        codes=[f'{j*10000+i+1:06d}' for i in range(400)]
        k=np.repeat(np.arange(400),n);t=np.tile(np.arange(n),400)
        px=10000+20*k+80*t+350*(t==n-1)
        hi=px+400;lo=px-350
        v=np.where(t==n-1,30000,20000)
        frames.append(pd.DataFrame(dict(market=m,BAS_DD=np.tile(dates,400),ISU_CD=np.repeat(codes,n),
            TDD_CLSPRC=px,CMPPREVDD_PRC=np.where(t==n-1,430,80),TDD_OPNPRC=px-100,TDD_HGPRC=hi,TDD_LWPRC=lo,
            ACC_TRDVOL=v,ACC_TRDVAL=px*v,LIST_SHRS=1000000,MKTCAP=px*1000000)))
        indices.append(pd.DataFrame(dict(day=dates,market=m,close=1000+3*np.arange(n))))
    raw=pd.concat(frames,ignore_index=True);idx=pd.concat(indices,ignore_index=True)
    monkeypatch.setattr(f.orig,'verify_panel',lambda market,codes:None)
    rows=f.capture_rows(raw,idx,dates)
    assert len(rows)==400
    assert all(r[0]=='core_pps_up' for r in rows)
    assert len({r[1] for r in rows})==400
    assert all(type(r[2]) is bool for r in rows)
    assert any(r[2] for r in rows)
    # The exact latest-day baseline must agree with the independent historical
    # feature-panel calculation, not just an arbitrary positive fixture.
    from research_energy_pro.pps_historical import feature_panel,selection_rows
    base=selection_rows(raw,idx,dates)
    ready=feature_panel(raw,dates)
    ready=ready[(ready.day==dates[-1])&f.native.ready_features(ready)]
    want=set(base.loc[base.day.eq(dates[-1]),'code'])&set(ready.code)&set(frames[0].ISU_CD)
    assert {r[1] for r in rows}==want
    core=set(base.loc[base.day.eq(dates[-1])&base.core,'code'])
    lookup=ready.set_index('code').to_dict('index')
    want_hits={c for c in want&core if f.flags(lookup[c])['core_pps'] is True}
    assert {r[1] for r in rows if r[2]}==want_hits
    with pytest.raises(ValueError,match='SOURCE_CUTOFF'):
        f.capture_rows(raw,idx,dates[:-1])
