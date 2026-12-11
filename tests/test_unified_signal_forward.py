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
