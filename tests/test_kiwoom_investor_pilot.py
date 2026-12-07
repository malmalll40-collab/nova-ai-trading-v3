from datetime import date,datetime
from pathlib import Path
import pytest
from krx_publication import KST
import nova_kiwoom_investor_pilot as m
from nova_kiwoom_program_pilot import post,INVESTOR_PATH
from nova_kiwoom_strength_pilot import native_strength

DAYS=[date(2026,11,30),date(2026,12,1),date(2026,12,2),date(2026,12,3),date(2026,12,4)]
TODAY=date(2026,12,8)
def payload():
    return {'return_code':0,'stk_invsr_orgn':[{'dt':d.strftime('%Y%m%d'),'frgnr_invsr':str(i-2),
            'orgn':'+2','ind_invsr':'-3'} for i,d in enumerate(DAYS)]}

def test_native_investor_keeps_signed_and_zero_values():
    result=m.native_investor(payload(),DAYS,TODAY)
    assert result['net5_native']=={'foreign':0,'institution':10,'individual':-15}
    assert result['positive_days']['foreign']==2 and result['joint_positive_days']==2
    assert result['series'][2]['foreign']==0
    assert not result['unit_verified'] and not result['scope_verified'] and not result['signal_authorized']

def test_native_investor_rejects_missing_duplicate_or_later_rows():
    for change in ('gap','duplicate','later','missing','decimal'):
        q=payload();rows=q['stk_invsr_orgn']
        if change=='gap':rows.pop()
        if change=='duplicate':rows.append(dict(rows[0]))
        if change=='later':rows.append(dict(rows[0],dt='20261207'))
        if change=='missing':rows[0].pop('orgn')
        if change=='decimal':rows[0]['orgn']='1.2'
        with pytest.raises(ValueError):m.native_investor(q,DAYS,TODAY)

def test_investor_request_exact_read_only_scope(monkeypatch):
    monkeypatch.setattr(m,'strength_plan',lambda symbol,now:({'stk_cd':'005930'},DAYS))
    body,days=m.plan('005930.KS',datetime(2026,12,8,7,59,tzinfo=KST))
    assert days==DAYS and body=={'stk_cd':'005930','dt':'20261204','amt_qty_tp':'2','trde_tp':'0','unit_tp':'1'}
    headers={'api-id':'ka10059','cont-yn':'N','next-key':''}
    for patch in ({'trde_tp':'1'},{'stk_cd':'123456'},{'unit_tp':'1000'},{'extra':'x'}):
        with pytest.raises(ValueError,match='INVESTOR_REQUEST_SCOPE'):post(None,INVESTOR_PATH,dict(body,**patch),headers)
    with pytest.raises(ValueError,match='INVESTOR_REQUEST_SCOPE'):post(None,INVESTOR_PATH,body,dict(headers,**{'cont-yn':'Y'}))

def test_strength_investor_alignment_only_same_symbol_and_dates():
    strength=native_strength({'return_code':0,'cntr_str_daly':[{'dt':d.strftime('%Y%m%d'),'cntr_str':str(90+i*5)} for i,d in enumerate(DAYS)]},DAYS,TODAY)
    investor=m.native_investor(payload(),DAYS,TODAY)
    strength['symbol']=investor['symbol']='005930.KS'
    r=m.align_native(strength,investor)
    assert r['rising_strength_joint_positive_days']==2 and r['strength_change_native_points']=='20'
    assert not r['signal_authorized'] and not r['historical_availability_verified']
    with pytest.raises(ValueError):m.align_native(strength,dict(investor,symbol='000660.KS'))

def test_chart_flow_explicit_and_no_new_signal():
    root=Path(__file__).resolve().parents[1]
    html=(root/'static/index.html').read_text()
    js=(root/'static/investor_flow.js').read_text()
    candles=(root/'static/candles.js').read_text()
    assert html.count('id="chartLoadFlowGraph"')==1 and 'id="chartLoadFlowGraph" class="secondary-button" disabled' in html
    assert 'loadChartFlow(s)' in candles and 'chartSymbolChanged(s)' in candles
    assert "res.symbol!==code" in js and "res.unit!=='shares'" in js and 'seen.has(r.date)' in js
    assert 'if(v===null)return;' in js and 'chartFlowPending!==run' in js
    assert "request('/api/market/flows',code,run.controller.signal)" in js
    assert '과거 날짜 재현 및 매수신호 미반영' in html
