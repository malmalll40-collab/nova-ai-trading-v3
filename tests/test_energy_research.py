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


    # Selected-date replay: future observations cannot change the result.
    from datetime import date,timedelta
    from nova_asof_decision import segment,evaluate
    ds=[(date(2025,1,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(180)]
    raw={d:(1000+i,1010+i,990+i,1000+i,10000,1,1000,(1000+i)*1000) for i,d in enumerate(ds)}
    ref={d:2000+i for i,d in enumerate(ds)}
    cutoff=ds[159]
    selected=date.fromisoformat(cutoff).isoformat()
    replay=evaluate('005930.KS',selected,ds,raw,ref)
    assert replay['status']=='READY' and len(replay['baseline']['votes'])==13
    assert replay['history_bars']==160 and not replay['orders_enabled']
    assert replay['five_core']['status']=='READY'
    assert replay['pro_local'] is not None and not replay['pro_local']['official_selection']
    assert replay==evaluate('005930.KS',selected,ds[:160],{d:raw[d] for d in ds[:160]},{d:ref[d] for d in ds[:160]})
    changed=dict(raw);changed[ds[140]]=tuple([1000,1010,990,1000,10000,1,2000,2000000])
    assert len(segment(ds,changed,cutoff))==19
    assert evaluate('005930.KS',selected,ds,changed,ref)['status']=='INSUFFICIENT'
    missing=dict(raw);del missing[cutoff]
    assert evaluate('005930.KS',selected,ds,missing,ref)['status']=='INSUFFICIENT'
    no_index=evaluate('005930.KS',selected,ds,raw,{})
    assert no_index['five_core']['status']=='UNAVAILABLE' and no_index['pro_local'] is None
