from datetime import date,datetime
from pathlib import Path
import pytest
from krx_publication import KST
import nova_kiwoom_strength_pilot as m
from nova_kiwoom_program_pilot import post,PROGRAM_PATH

DAYS=[date(2026,11,30),date(2026,12,1),date(2026,12,2),date(2026,12,3),date(2026,12,4)]
TODAY=date(2026,12,8)
def payload():
    return {'return_code':0,'cntr_str_daly':[{'dt':d.strftime('%Y%m%d'),'cntr_str':str(90+i*5)} for i,d in enumerate(DAYS)]}

def test_strength_native_only_completed_rows():
    q=payload()
    q['cntr_str_daly'].insert(0,{'dt':'20261208','cntr_str':'999'})
    q['cntr_str_daly'].insert(1,{'dt':'20261207','cntr_str':'999'})
    result=m.native_strength(q,DAYS,TODAY)
    assert result['latest_native_strength']=='110' and result['mean5_native_strength']=='100'
    assert result['change5_native_points']=='20' and len(result['series'])==5
    assert not result['scope_verified'] and not result['unit_verified'] and not result['signal_authorized']

def test_strength_rejects_gaps_duplicates_future_zero():
    for change in ('gap','duplicate','future','zero'):
        q=payload();rows=q['cntr_str_daly']
        if change=='gap':rows.pop()
        if change=='duplicate':rows.append(dict(rows[0]))
        if change=='future':rows.append({'dt':'20261209','cntr_str':'100'})
        if change=='zero':rows[0]['cntr_str']='0'
        with pytest.raises(ValueError):m.native_strength(q,DAYS,TODAY)

def test_strength_plan_uses_published_day_and_blocks_arbitrary_requests(monkeypatch):
    cal=DAYS+[date(2026,12,7),TODAY]
    monkeypatch.setattr(m,'get_krx_session_dates',lambda *a:cal)
    body,days=m.plan('005930.KS',datetime(2026,12,8,7,59,tzinfo=KST))
    assert body=={'stk_cd':'005930'} and days==DAYS
    assert m.plan('005930.KS',datetime(2026,12,8,8,0,tzinfo=KST))[1][-1]==date(2026,12,7)
    with pytest.raises(ValueError):m.plan('123456.KS',datetime(2026,12,8,8,0,tzinfo=KST))
    with pytest.raises(ValueError,match='STRENGTH_REQUEST_SCOPE'):
        post(None,PROGRAM_PATH,{'stk_cd':'123456'},{'api-id':'ka10047','cont-yn':'N','next-key':''})

def test_chart_flow_navigation_contract():
    root=Path(__file__).resolve().parents[1]
    html=(root/'static/index.html').read_text()
    candles=(root/'static/candles.js').read_text()
    flow=(root/'static/investor_flow.js').read_text()
    assert html.count('id="chartOpenInvestorFlow"')==1
    assert 'id="chartOpenInvestorFlow" class="secondary-button" disabled' in html
    assert 'historical||datePending||!base||base.is_demo!==false' in candles
    assert 'current.symbol!==base.symbol' in candles
    assert 'openSymbol(s,{fromChart:true})' in candles
    assert "selected='';stopTimer();" in flow
    assert "KIS·네이버 기존 조회 화면" in html
