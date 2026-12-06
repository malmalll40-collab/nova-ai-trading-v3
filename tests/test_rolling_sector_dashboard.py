from datetime import datetime,timedelta,date
from decimal import Decimal
from pathlib import Path
import nova_rolling_sector_dashboard as m
from krx_publication import KST
NOW=datetime(2026,12,7,7,tzinfo=KST)
DAYS=['20261126','20261127','20261130','20261201','20261202','20261203']

def panel(days):
    return {d:{market:{'valid':{('broad',market):Decimal(100+i),('group','up'):Decimal(100+2*i),('group','down'):Decimal(100-i)},'quarantine':{}} for market in m.SERVICES} for i,d in enumerate(days)}

def test_publication_cutoff(monkeypatch):
    monkeypatch.setattr(m,'get_krx_session_dates',lambda *a:[date.fromisoformat(d) for d in DAYS+['20261204','20261207']])
    assert m.expected(NOW)==DAYS
    assert m.expected(NOW.replace(hour=8))==DAYS+['20261204']

def test_six_day_features_and_no_promotion():
    r=m.summary(DAYS,panel(DAYS),{},NOW)
    assert r['contiguous_latest_sessions']==6 and r['provider_calls']==0
    assert r['markets']['KOSPI']['5']['outperforming']==1
    assert r['markets']['KOSPI']['20']['state']=='INSUFFICIENT_CONTIGUOUS_HISTORY'
    assert not r['orders_enabled'] and not r['live_promotion_authorized'] and not r['program_data_verified']

def test_missing_latest_and_interior_do_not_bridge():
    p=panel(DAYS);p.pop(DAYS[-1])
    assert m.summary(DAYS,p,{},NOW)['contiguous_latest_sessions']==0
    p=panel(DAYS);p.pop(DAYS[2])
    r=m.summary(DAYS,p,{DAYS[2]:'close'},NOW)
    assert r['contiguous_latest_sessions']==3
    assert r['markets']['KOSDAQ']['5']['state']=='INSUFFICIENT_CONTIGUOUS_HISTORY'

def test_twenty_day_window_and_quarantine():
    d=[(date(2026,11,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(21)]
    p=panel(d);p[d[2]]['KOSPI']['quarantine'][('group','up')]='NOT_REPORTED'
    p[d[2]]['KOSPI']['valid'].pop(('group','up'))
    r=m.summary(d,p,{},NOW)
    assert r['markets']['KOSPI']['20']['indices']==1
    assert r['markets']['KOSPI']['5']['indices']==2

def test_dashboard_manual_ui_and_cache():
    h=Path('static/index.html').read_text();j=Path('static/sector_program.js').read_text();sw=Path('static/sw.js').read_text()
    assert 'id="sectorProgramPanel"' in h and 'id="sectorProgramRefresh"' in h
    assert j.count("fetch('/api/research/sector-program-dashboard'")==1 and 'b.onclick=refresh' in j
    assert 'setInterval(' not in j and "path==='/static/sector_program.js'?'-sector1'" in sw
