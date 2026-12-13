import json
import pytest
from fastapi.testclient import TestClient
from forward_shadow import daily_archive
import nova_market_snapshot as m
import server


def archive(day, close):
    payloads = {}
    for service, market in [('stk_bydd_trd', 'KOSPI'), ('ksq_bydd_trd', 'KOSDAQ')]:
        from nova_aae_precision_runtime_readback import NUMERIC
        row = dict.fromkeys(NUMERIC, '10')
        row.update(BAS_DD=day, MKT_NM=market,
                   ISU_CD='000001' if market == 'KOSPI' else '000002',
                   CMPPREVDD_PRC='-1' if market == 'KOSPI' else '1')
        payloads[service] = json.dumps({'OutBlock_1': [row]}).encode()
    for service, market in [('kospi_dd_trd','KOSPI'), ('kosdaq_dd_trd','KOSDAQ')]:
        row = dict(BAS_DD=day, IDX_NM=market, CLSPRC_IDX=str(close))
        payloads[service] = json.dumps({'OutBlock_1': [row]}).encode()
    packed, digest = daily_archive.encode(payloads)
    return day, packed, digest, 2, dict(day=day, complete=True, source='KRX_OFFICIAL')


def test_display_uses_verified_sessions_only():
    days = ['20261201','20261202','20261203']
    a, b = archive(days[0], 100), archive(days[1], 101)
    p = m.project([b, a], days)
    assert p['counts'] == [1,0,1]
    assert p['indices']['KOSPI']['change'] == 1
    assert p['day'] < p['eligible']
    assert m.project([b], days)['indices']['KOSDAQ']['change'] is None
    assert m.project([archive(days[2],99),a],days)['previous'] is None
    with pytest.raises(ValueError):
        m.project([b], days[:1])
    with pytest.raises(ValueError):
        m.project([(b[0], b[1], '0'*64, *b[3:])], days)
    with pytest.raises(ValueError):
        m.project([(*b[:3], 10, b[4])], days)


def test_storage_failure_does_not_expose_diagnostics(monkeypatch):
    def fail(_):
        raise RuntimeError('sensitive fixture')
    monkeypatch.setattr(m, 'read_snapshot', fail)
    monkeypatch.setattr(server, '_authorize', lambda _: None)
    r = TestClient(server.app).get('/api/market/snapshot')
    assert r.status_code == 503 and 'sensitive fixture' not in r.text
