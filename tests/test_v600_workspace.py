"""Mobile workspace contract; ensure the reorganized DOM retains critical controls."""
from bs4 import BeautifulSoup
from pathlib import Path
import server

def html():
    return BeautifulSoup(server.index().body.decode(),'html.parser')

def test_five_primary_tabs_and_existing_research_destinations():
    s=html()
    assert [b.get('data-view') or b.get('id') for b in s.select('.terminal-nav > button')]==['home','recommendations','analyze','research','more']
    assert s.select_one('.terminal-nav #v5MoreNav')['aria-controls']=='v5MoreMenu'
    assert {b['data-view'] for b in s.select('#v5MoreMenu button[data-view]')}=={'guide','watchlist','paper'}
    assert len(s.select('#v5MoreMenu button'))==7
    assert [x.text for x in s.select('#stockTabs .stock-switch button')]==['차트','분석','뉴스','재무·공시']
    assert s.select_one('#researchDirectory [data-view="backtest"]')
    assert s.select_one('#view-forward #forwardPanel')
    assert s.select_one('#view-evolution #paperEvolutionTitle')
    assert not s.select_one('#view-paper #paperEvolutionTitle')
    assert s.select_one('#view-research #forwardShadowPanel')
    for x in ('home','analyze','recommendations','watchlist','finance','news','guide','backtest','research','paper'):
        assert len(s.select('#view-'+x))==1

def test_controls_and_results_are_independently_accessible():
    s=html()
    for x in ('pattern','recommend'):
        for field in ('Source','Market','Depth','Scan','Cancel','Status','Results'):
            assert len(s.select('#'+x+field))==1
    assert s.select_one('#v6-search-controls') is None
    assert s.select_one('.v6-search-controls #patternScan')
    assert s.select_one('.v6-search-controls #recommendScan')
    assert s.select_one('#v6FullResults #recommendResults')
    assert s.select_one('#v6PatternResults #patternResults')
    assert s.select_one('[data-v6-recommend-target="fullMarketMenu"]')['aria-controls']=='fullMarketMenu v6FullResults'
    assert s.select_one('[data-v6-recommend-target="patternMenu"]')['aria-controls']=='patternMenu v6PatternResults'
    assert not s.select_one('[data-v6-recommend-target="v6FullResults"]')
    assert s.select_one('[data-v6-recommend-target="signalSearchMenu"]')['aria-controls']=='signalSearchMenu v6SignalSearchResults'
    assert s.select_one('#signalSearchMenu #signalSearchRun') and s.select_one('#v6SignalSearchResults #signalSearchResults')
    assert s.select_one('script[src*="/static/signal_search.js?"]')['src'].endswith('-pps3-dateclarity1-latest3-ux1')
    assert {x['value'] for x in s.select('#signalSearchKinds input')}=={'atr','energy','pro','ai','pps_atr','pps_energy','pps_pro','pps_core'}
    assert "pps-research-v1-pps-search3" in Path('static/sw.js').read_text()
    assert "path==='/static/signal_search.js'?'-pps3-dateclarity1-latest3-ux1'" in Path('static/sw.js').read_text()
    assert "path==='/static/recommendations.js'?'-dateclarity1-ux1'" in Path('static/sw.js').read_text()
    assert "path==='/static/candles.js'?'-ppschart4-chartfix1-minute2-rate1-flowlink1-flowgraph1-strength2-kiwoomws2'" in Path('static/sw.js').read_text()
    assert "path==='/static/investor_flow.js'?'-flowlink1-flowgraph1-strength2'" in Path('static/sw.js').read_text()
    assert s.select_one('script[src*="/static/investor_flow.js?"]')['src'].endswith('-flowlink1-flowgraph1-strength2')
    assert "path==='/static/terminal.css'?'-date6-ux1'" in Path('static/sw.js').read_text()
    assert "path==='/static/app.js'?'-date6-paper1'" in Path('static/sw.js').read_text()
    assert [o['value'] for o in s.select('#signalSearchLookback option')]==['1','3','5','10','20','30']
    assert s.select_one('#terminalSettings').name=='section'
    assert s.select_one('#authBadge[data-state="checking"]')
    assert s.select_one('#guideWorkflowTitle')
    assert s.select_one('#popularPanel #popularLoad')
    assert s.select_one('#v45Load')

def test_chart_and_risk_summary_preserve_research_links():
    s=html()
    for x in ('v6SignalLabel','v6SignalReason','v6SignalDate','v6Reference','v6Stop','v6Target','chartPanel','candleChartOverlay','tradeDecisionPanel','riskOverviewPanel','candleResearchPanel'):
        assert len(s.select('#'+x))==1
    assert s.select_one('#chartViewport .terminal-expand #tvCompareOpen')
    assert s.select_one('#chartViewport .terminal-expand #chartExpand')
    assert s.select_one('link[href*="/static/terminal.css?"]')['href'].endswith('-date6-ux1')
    assert s.select_one('#ppsChartOverlay') and s.select_one('#ppsChartStatus')
    assert not s.select_one('#legacyBuyOverlay').has_attr('checked')
    assert not s.select_one('#legacySellOverlay').has_attr('checked')
    assert s.select_one('#fiveCoreOverlay').has_attr('checked')
    assert s.select_one('#ppsChartOverlay').has_attr('checked')
    assert s.select_one('script[src*="/static/candles.js?"]')['src'].endswith('-ppschart4-chartfix1-minute2-rate1-flowlink1-flowgraph1-strength2-kiwoomws2')
    ids=[t['id'] for t in s.select('[id]')]
    assert len(ids)==len(set(ids))

def test_home_has_no_automatic_market_scan_and_versioned_assets():
    js=Path('static/app.js').read_text()
    assert "selectView('analyze');" in js and "showExample()" in js
    assert "view==='analyze')analyze()" in js
    assert "if(!b||b.disabled||PREVIEW)return;" in js
    assert "nova-v6-recent-symbols" in js
    s=html()
    assert s.select_one('#v6MarketRefresh')
    assert s.select_one('#v6RecentStocks')
    assert s.select_one('#v6HomeFull') and s.select_one('#v6HomePattern')


def test_search_clarity_preserves_independent_preview_and_accessibility():
    s=html()
    assert s.select_one('#recommendStatus')['role']=='status'
    assert s.select_one('#signalSearchStatus')['aria-live']=='polite'
    assert not s.select_one('.research-shortcuts').has_attr('open')
    assert len(s.select('.research-shortcuts [data-research-target]'))==13
    js=Path('static/signal_search.js').read_text()
    assert 'if(previewAvailable)appendPreviewControl' in js
    assert 'await appendPricePreview(box,p,headers,controller.signal,rev)' not in js
    assert 'previewActive?.abort()' in js
    assert '서버 처리 종료 여부는 확인되지 않았습니다.' in js
    rec=Path('static/recommendations.js').read_text()
    assert 'nova-scan-verdict' in rec and '자료 제한 · 전체 판단 불가' in rec
    assert 'nova-scan-verdict' in Path('static/terminal.css').read_text()


def test_shared_data_status_is_manual_and_separate_from_scan_results():
    s=html()
    for selector in ('#view-home #homeAaeStatus','#view-recommendations #recommendAaeStatus'):
        panel=s.select_one(selector)
        assert panel and panel.select_one('[data-aae-refresh]')
        assert panel.select_one('[data-aae-summary]')['role']=='status'
        assert not panel.has_attr('open')
    j=Path('static/aae_dashboard.js').read_text()
    assert j.count("fetch('/api/research/aae-dashboard'")==1
    assert 'setInterval(' not in j and 'renderShared(p)' in j
    assert 'generation++' in j and 'rev!==generation' in j
    assert s.select_one('#novaConnectionPanel #novaConnectionRefresh')
    assert "fetch('/api/status'" in j and '설정됨 · 호출 미검증' in j
    assert '동일 연구 범위 비교 · 순위 및 추천 아님' in j
    assert "path==='/static/aae_dashboard.js'?'-aae2-ux2'" in Path('static/sw.js').read_text()
