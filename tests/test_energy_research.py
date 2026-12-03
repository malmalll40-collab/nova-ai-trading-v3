import hashlib
import pytest
import nova_energy_research as e

def test_energy_setup_boundaries_and_missing_data():
    assert e.energy_setup('BUY',.04,.999,.01)['qualified']
    for c,a,v,r in [('HOLD',.04,.9,.01),('BUY',.04001,.9,.01),('BUY',.04,1,.01),('BUY',.04,.9,0),('BUY',.002,.9,.01)]:
        assert not e.energy_setup(c,a,v,r)['qualified']
    assert e.energy_setup('BUY',.03,float('nan'),.01) is None
    assert e.energy_setup(None,.03,.8,.02) is None
    assert not e.energy_setup('BUY',.03,.8,.02)['market_rank_verified']

def test_private_report_fails_closed_on_count_and_checksum(monkeypatch):
    rows=[('20261002','373220.KS'),('20261007','012750.KS')]
    monkeypatch.setattr(e,'COUNT',2)
    monkeypatch.setattr(e,'CHECKSUM',hashlib.md5(b'20261002,373220.KS\n20261007,012750.KS').hexdigest())
    r=e.checked_report(rows[::-1])
    assert r['rows'][0]=={'day':'20261007','symbol':'012750.KS'}
    assert r['price_verified'] is False and r['orders_enabled'] is False
    for v in [rows[:1],rows[:1]*2,[rows[0],('20261130','012750.KS')],[rows[0],('20261007','011200.KS')]]:
        with pytest.raises(ValueError):e.checked_report(v)

    monkeypatch.setattr(e,'PRO_COUNT',1)
    monkeypatch.setattr(e,'PRO_CHECKSUM',hashlib.sha256(b'20261002,373220.KS').hexdigest())
    assert e.checked_pro_rows(rows[:1],r)==[{'day':'20261002','symbol':'373220.KS'}]
    for bad in ([],rows,rows[1:], [('20261002','373220.KQ')]):
        with pytest.raises(ValueError):e.checked_pro_rows(bad,r)

    # New private projection: verify pinned digest and exact historical identity.
    import json
    entries=[dict(day='20261002',symbol='373220.KS',decision_changed=False,stock_probability=None)]
    payload=dict(id='PRO-EXPLANATION-20261127-V1',cutoff=e.CUTOFF,kind='HISTORICAL_RESEARCH_ONLY',pro_checksum=e.PRO_CHECKSUM,horizon=5,fee_bps_per_side=60,
        orders_enabled=False,decision_changed=False,stock_probability_available=False,price_verified=False,independent_holdout=False,entries=entries)
    body=json.dumps(payload)
    digest=hashlib.sha256(body.encode()).hexdigest()
    monkeypatch.setattr(e,'EXPLANATION_SHA',digest)
    keys=[dict(day='20261002',symbol='373220.KS')]
    assert e.checked_explanations((body,digest),keys)==entries
    for bad in (None,(body+' ',digest),(body,'0'*64)):
        with pytest.raises(ValueError):e.checked_explanations(bad,keys)
    with pytest.raises(ValueError):e.checked_explanations((body,digest),[dict(day='20261002',symbol='373220.KQ')])

def test_kis_category_never_copies_untrusted_payload():
    assert e.safe_kis_category(RuntimeError('KIS_HTTP_401'))=='KIS_HTTP_401'
    assert e.safe_kis_category(RuntimeError('KIS_TOKEN_DATABASE_UNAVAILABLE'))=='KIS_TOKEN_DATABASE_UNAVAILABLE'
    assert e.safe_kis_category(RuntimeError('KIS 시세 오류 EGW00201: SECRET'))=='KIS_BROKER_EGW00201'
    assert e.safe_kis_category(RuntimeError('password=SECRET'))=='UNCLASSIFIED'
    assert e.safe_kis_category(RuntimeError('KIS 접근토큰 발급 실패. SECRET'))=='KIS_TOKEN_ISSUE_FAILED'

def test_history_endpoint_auth_and_no_kis_call(monkeypatch):
    import server
    from fastapi import HTTPException
    called=[]
    def deny(_):raise HTTPException(401,'UNAUTHORIZED')
    monkeypatch.setattr(server,'_authorize',deny)
    monkeypatch.setattr(server,'read_energy_report',lambda d:called.append(d))
    with pytest.raises(HTTPException) as err:server.energy_history(None)
    assert err.value.status_code==401 and not called
    monkeypatch.setattr(server,'_authorize',lambda _:None)
    monkeypatch.setattr(server,'_limit',lambda _:None)
    monkeypatch.setattr(server,'read_energy_report',lambda _: {'status':'READY','orders_enabled':False})
    res=server.energy_history(None)
    assert res.status_code==200 and 'no-store' in res.headers['cache-control']
    def broken(_):raise RuntimeError('private DSN')
    monkeypatch.setattr(server,'read_energy_report',broken)
    with pytest.raises(HTTPException) as err:server.energy_history(None)
    assert err.value.status_code==503 and err.value.detail=='ENERGY_RESEARCH_DATABASE_UNAVAILABLE'


    # Historical date projection uses observed sessions, never a future bar in as-of mode.
    from nova_chart_archive import project, request_args, DateUnavailable
    days={'20260115','20260116','20260119','20260120','20260121'}
    bars={d:(100,110,90,105,1000) for d in days}
    a=project('005930.KS','2026-01-18',30,False,days,bars)
    assert a['selected_day']=='2026-01-16' and a['before']==1 and a['after']==3
    b=project('005930.KS','2026-01-18',30,True,days,bars)
    assert b['after']==0 and b['chart']['dates'][-1]=='2026-01-16'
    assert not b['orders_enabled'] and not b['calendar_verified']
    with pytest.raises(DateUnavailable):
        project('005930.KS','2026-01-18',30,False,days,{d:v for d,v in bars.items() if d!='20260116'})
    for args in [('005930','2026-01-18',30,False),('005930.KS','2026-11-26',30,False),('005930.KS','2026-01-18',1000,False)]:
        with pytest.raises(ValueError):request_args(*args)


    # A known case: a centered view must retain both sides, even for 120 sessions.
    from datetime import date,timedelta
    day=date(2026,1,2)
    seq=[(day+timedelta(days=i)).strftime('%Y%m%d') for i in range(-120,121)]
    bars={d:(100,110,90,105,1000) for d in seq}
    z=project('000660.KS','2026-01-02',120,False,set(seq),bars)
    assert z['before']==120 and z['after']==120 and len(z['chart']['dates'])==241
    z=project('000660.KS','2026-01-02',120,True,set(seq),bars)
    assert z['before']==120 and z['after']==0
    monkeypatch.setattr(e,'report_in_transaction',lambda cur,conn: {'rows':[{'day':'20260102','symbol':'000660.KS'},{'day':'20260103','symbol':'005930.KS'}],'pro_status':'READY','pro_rows':[{'day':'20260102','symbol':'000660.KS'}]})
    class Cursor:
        connection=None
    s=e.window_signals(Cursor(),'000660.KS',['2026-01-02'])
    assert s['energy']==s['pro']==['20260102'] and s['price_verified'] is False


    # Reconstructed fixed-rule signals must not depend on later bars.
    from nova_chart_replay import replay
    import pandas as pd
    seq=pd.bdate_range('2025-01-02',periods=180).strftime('%Y%m%d').tolist()
    bars={d:(1000+i*2,1005+i*2,995+i*2,1000+i*2,10000) for i,d in enumerate(seq)}
    meta={d:(0 if i==0 else 2,1000,bars[d][3]*1000) for i,d in enumerate(seq)}
    market={date.fromisoformat(d).isoformat():2000+i for i,d in enumerate(seq)}
    visible=[date.fromisoformat(d).isoformat() for d in seq[80:150]]
    whole=replay(seq,bars,meta,visible,market)
    prefix=replay(seq[:150],bars,meta,visible,market)
    assert whole==prefix and whole['observation_count']==70
    assert all(x['five_core_status']=='READY' and x['outcome_status']=='NOT_COMPUTED' for x in whole['observations'])
    assert all(v is not None for v in whole['ema20']+whole['ema50'])
    # After a share-count discontinuity, the next 65 candles cannot be reconstructed.
    altered=dict(meta)
    for d in seq[100:]:
        altered[d]=(meta[d][0],2000,bars[d][3]*2000)
    guarded=replay(seq,bars,altered,visible,market)
    assert guarded['observation_count']==20
    assert guarded['ema20'][20] is None
    noindex=replay(seq,bars,meta,visible,{})
    assert all(x['five_core'] is None for x in noindex['observations'])
