"""Run against a local NOVA server with Playwright Chromium, without brokerage or DB keys."""
import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright, expect


def open_view(page, name):
    button = page.locator(f'[data-view="{name}"]')
    parent = {'news':'analyze','finance':'analyze','backtest':'research',
              'guide':'more','paper':'more','watchlist':'more'}.get(name, name)
    if not button.is_visible():
        page.locator(f'.terminal-nav [data-view="{parent}"]').click()
    button.click()
    expect(button).to_have_attribute('aria-current', 'page')
    active = page.locator('.terminal-nav > .active')
    expect(active).to_have_count(1)
    expect(active).to_have_attribute('data-view', parent)
    expect(active).to_have_attribute('aria-current','page')


def responsive_routes(page):
    routes = {
        'home': '#v6HomeTitle', 'analyze': '#candleCanvas',
        'recommendations': '#recommendTitle', 'watchlist': '#watchList',
        'research': '#reportSearch', 'finance': '#financeStatus',
        'news': '#newsTitle', 'guide': '#guideTitle', 'backtest': '#backtestWelcome',
    }
    for width in (320, 360, 384, 412, 768, 1366):
        page.set_viewport_size({'width': width, 'height': 832})
        for name, selector in routes.items():
            open_view(page, name)
            expect(page.locator(selector)).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, name)
        assert page.locator('.terminal-nav > button').count() == 5
        assert page.locator('.terminal-nav > button').evaluate_all(
            '(buttons) => buttons.every(b => b.getBoundingClientRect().height >= 44)'
        )
    page.set_viewport_size({'width': 384, 'height': 832})
    open_view(page,'analyze')
    for width in (320,384,768):
        page.set_viewport_size({'width':width,'height':832})
        for expanded in (False,True):
            if expanded:page.locator('#chartExpand').click()
            page.wait_for_function("""() => {
                const c=document.querySelector('#candleCanvas').getBoundingClientRect();
                return c.height>0 && ['#chartExpand','#tvCompareOpen'].every(sel=>{
                    const b=document.querySelector(sel).getBoundingClientRect();
                    return b.height>=44 && b.bottom<=c.top+1 && b.left>=0 && b.right<=innerWidth+1;
                });
            }""")
            if expanded:page.locator('#chartExpand').click()
    page.set_viewport_size({'width':384,'height':832})


def independent_searches(page):
    jobs = {p: {'status': 'idle', 'fsc_configured': True, 'krx_configured': True}
            for p in ('full', 'pattern')}
    posted = []
    offline = {'value': False}

    def scanner(route):
        path = urlparse(route.request.url).path
        if path.endswith('/status'):
            if offline['value']:
                route.fulfill(status=503,json={'detail':'fixture reconnect'})
                return
            route.fulfill(json={'profiles': jobs})
            return
        body = route.request.post_data_json
        profile = body['profile']
        posted.append((path.rsplit('/', 1)[-1], profile))
        if path.endswith('/run'):
            jobs[profile].update(body, status='running' if profile == 'full' else 'queued',
                                 job_id=('a' if profile == 'full' else 'b') * 16)
        elif path.endswith('/cancel'):
            jobs[profile]['status'] = 'cancelled'
        else:
            raise AssertionError(path)
        route.fulfill(json=jobs[profile])

    page.route('**/api/recommendations/status?profile=all', scanner)
    page.route('**/api/recommendations/run', scanner)
    page.route('**/api/recommendations/cancel', scanner)
    open_view(page, 'recommendations')
    expect(page.locator('#signalSearchMenu')).to_be_visible()
    page.locator('[data-v6-recommend-target="fullMarketMenu"]').click()
    expect(page.locator('#patternMenu')).to_be_hidden()
    page.locator('#recommendMarket').select_option('kospi')
    page.locator('#recommendScan').click()
    page.locator('[data-v6-recommend-target="patternMenu"]').click()
    expect(page.locator('#fullMarketMenu')).to_be_hidden()
    page.locator('#patternMarket').select_option('kosdaq')
    page.locator('#patternScan').click()
    expect(page.locator('#patternScanState')).to_have_attribute('data-state','running')
    jobs['full']['progress']={'phase':'deep','done':11,'total':48}
    jobs['pattern']['status']='running'
    jobs['pattern']['progress']={'phase':'deep','done':7,'total':48}
    page.evaluate('window.NOVAScanner.load()')
    expect(page.locator('#patternScanCount')).to_have_text('7 / 48')
    offline['value']=True
    page.evaluate('window.NOVAScanner.load()')
    expect(page.locator('#patternScanState')).to_have_attribute('data-state','reconnecting')
    expect(page.locator('#patternScanCount')).to_have_text('7 / 48')
    expect(page.locator('#patternScan')).to_be_disabled()
    offline['value']=False
    jobs['pattern']['progress']['done']=8
    page.evaluate('window.NOVAScanner.load()')
    expect(page.locator('#patternScanState')).to_have_attribute('data-state','running')
    expect(page.locator('#patternScanCount')).to_have_text('8 / 48')
    page.locator('#patternCancel').click()
    page.locator('[data-v6-recommend-target="fullMarketMenu"]').click()
    expect(page.locator('#recommendMarket')).to_have_value('kospi')
    expect(page.locator('#recommendCancel')).to_be_enabled()
    page.locator('#recommendCancel').click()
    expect(page.locator('#recommendCancel')).to_be_disabled()
    assert posted == [('run', 'full'), ('run', 'pattern'), ('cancel', 'pattern'), ('cancel', 'full')]
    # A signed-in device no longer has a legacy tab token. Model an HttpOnly
    # cookie at the transport boundary, then test actual 401 and bearer fallback.
    page.evaluate("sessionStorage.removeItem('nova3-token')")
    page.context.add_cookies([{'name':'nova_search_fixture','value':'cookie-only','url':page.url,'httpOnly':True}])
    signal_requests=[]
    def selected_signal(route):
        h=route.request.all_headers()
        signal_requests.append(('nova_search_fixture=cookie-only' in h.get('cookie',''),h.get('authorization')))
        if not signal_requests[-1][0] and signal_requests[-1][1]!='Bearer legacy-fixture':
            route.fulfill(status=401,json={'detail':'fixture unauthenticated'})
        else:
            route.fulfill(json={'version':'NOVA-SIGNAL-SEARCH-V1','day':'20261203','latest_published':'20261203','days':['20261203'],'research_only':True,'orders_enabled':False,'status':'READY','rows':[],'missing':[]})
    page.route('**/api/research/signal-search?**',selected_signal)
    page.locator('[data-v6-recommend-target="signalSearchMenu"]').click()
    expect(page.locator('#fullMarketMenu')).to_be_hidden()
    expect(page.locator('#patternMenu')).to_be_hidden()
    assert page.evaluate("sessionStorage.getItem('nova3-token')===null && !document.cookie.includes('nova_search_fixture')")
    page.locator('#signalSearchRun').click()
    expect(page.locator('#signalSearchStatus')).to_contain_text('검색 완료 · 0건')
    assert signal_requests==[(True,None)]
    expect(page.locator('#signalSearchDay')).to_have_attribute('max','2026-12-03')
    page.locator('#goldDate summary').click()
    page.locator('#signalSearchDay').fill('2026-12-02')
    page.locator('#signalSearchLatest').click()
    expect(page.locator('#signalSearchDay')).to_have_value('')
    expect(page.locator('#signalSearchStatus')).to_contain_text('검색 완료 · 0건')
    assert signal_requests==[(True,None),(True,None)]
    page.context.clear_cookies(name='nova_search_fixture')
    page.locator('#signalSearchRun').click()
    expect(page.locator('#signalSearchStatus')).to_contain_text('로그인 필요 또는 만료')
    page.evaluate("sessionStorage.setItem('nova3-token','legacy-fixture')")
    page.locator('#signalSearchRun').click()
    expect(page.locator('#signalSearchStatus')).to_contain_text('검색 완료 · 0건')
    assert signal_requests==[(True,None),(True,None),(False,None),(False,'Bearer legacy-fixture')]
    page.evaluate("sessionStorage.removeItem('nova3-token')")
    page.unroute('**/api/research/signal-search?**',selected_signal)
    preview_calls=[]
    def failed_preview(route):
        preview_calls.append(route.request.url)
        route.fulfill(status=503,json={'detail':'fixture preview unavailable'})
    page.route('**/api/research/hybrid-preview',failed_preview)
    def named_signal(route):
        assert parse_qs(urlparse(route.request.url).query)['lookback']==['30']
        route.fulfill(json={'version':'NOVA-SIGNAL-SEARCH-V1','day':'20261203','latest_published':'20261203','days':['20261203'],'research_only':True,'orders_enabled':False,'status':'READY','latest_completed':'20261203','latest_price_preview_available_to_request':True,'return_order':{'version':'NOVA-PPS-RETURN-ORDER-V1','research_only':True,'orders_enabled':False,'individual_prediction':False,'retrospective':True,'mature_cutoff':'20261126'},'rows':[{'day':'20261203','symbol':'089860.KS','signals':['pro'],'research_rank':1,'return_research':{'status':'AVAILABLE','mean_net_pct':8.47825,'known_n':15,'lane':'pro','cohort':'PPS'},'pps_grade':{'grade':'A','research_only':True,'orders_enabled':False},'name':'롯데렌탈','name_asof':'20261203'}],'missing':[]})
    page.route('**/api/research/signal-search?**',named_signal)
    page.locator('#signalSearchLookback').select_option('30')
    page.locator('#signalSearchRun').click()
    expect(page.locator('#signalSearchResults .recommend-name')).to_have_text('롯데렌탈')
    expect(page.locator('#signalSearchResults')).to_contain_text('#1 · 과거 평균 +8.48%')
    expect(page.locator('#signalSearchResults')).to_contain_text('소표본 주의')
    expect(page.locator('#signalSearchResults')).to_contain_text('PPS A · ATR PPS 우선 검증군')
    expect(page.locator('#signalSearchResults p.recommend-meta')).to_contain_text('089860.KS')
    expect(page.get_by_role('button',name='KIS 가격자료 조회',exact=True)).to_be_visible()
    assert not preview_calls, 'Optional preview must not run automatically'
    page.get_by_role('button',name='KIS 가격자료 조회',exact=True).click()
    expect(page.locator('#signalSearchResults')).to_contain_text('조기 가격자료 조회 불가')
    expect(page.locator('#signalSearchResults .recommend-name')).to_have_text('롯데렌탈')
    expect(page.locator('#signalSearchStatus')).to_contain_text('검색 완료 · 1건')
    assert len(preview_calls)==1
    page.unroute('**/api/research/hybrid-preview',failed_preview)
    calls=[]
    def signal_chart(route):
        calls.append(parse_qs(urlparse(route.request.url).query))
        from datetime import date,timedelta
        ds=[(date(2026,12,3)+timedelta(days=i)).isoformat() for i in range(-30,31)]
        route.fulfill(json={'status':'READY','symbol':'089860.KS','requested_day':'2026-12-03','selected_day':'2026-12-03','asof':False,'source':'KRX_ARCHIVE','orders_enabled':False,'research_only':True,'calendar_verified':False,'before':30,'after':30,'pps_signals':{'status':'PARTIAL','symbol':'089860.KS','research_only':True,'price_verified':False,'orders_enabled':False,'covered_days':['20261203'],'rows':[{'day':'20261203','lanes':['atr','energy','pro'],'score':4,'features':{'p20':.8,'p120':.55,'peer_rs':.8,'atr_pct':.03,'vr':1.2,'dist_atr':.5}}]},'chart':{'dates':ds,'open':[100]*61,'high':[110]*61,'low':[95]*61,'close':[105]*61,'volume':[1000]*61,'partial':[False]*61}})
    page.route('**/api/chart/signal-date?**',signal_chart)
    page.locator('#signalSearchResults .recommend-open').click()
    expect(page.locator('#terminalTicker')).to_contain_text('2026-12-03')
    expect(page.locator('#terminalSource')).to_have_text('과거 일봉')
    expect(page.locator('#terminalNotice')).to_contain_text('이후 30거래일')
    canvas=page.locator('#candleCanvas')
    expect(canvas).to_have_attribute('data-window-count','61')
    expect(page.locator('#ppsChartStatus')).to_contain_text('PPS 날짜 신호 1건')
    expect(page.locator('#ppsChartStatus')).to_contain_text('일부 날짜 미확인')
    expect(page.locator('#candleDetails')).to_contain_text('120일 위치 55.00%')
    page.locator('label:has(#ppsChartOverlay)').click()
    expect(page.locator('#ppsChartOverlay')).not_to_be_checked()
    expect(page.locator('#ppsChartStatus')).to_have_text('PPS 표시 꺼짐')
    page.locator('label:has(#ppsChartOverlay)').click()
    expect(page.locator('#ppsChartOverlay')).to_be_checked()
    expect(page.locator('#ppsChartStatus')).to_contain_text('PPS 날짜 신호 1건')
    # CDP dispatches native trusted touch input (not JS synthetic events).
    canvas.scroll_into_view_if_needed()
    session=page.context.new_cdp_session(page)
    def center():
        box=canvas.bounding_box()
        assert box and box['width']>150 and box['height']>150
        return box['x']+box['width']/2,box['y']+box['height']/2
    def touch(kind,points):
        session.send('Input.dispatchTouchEvent',{'type':kind,'touchPoints':[{'x':x,'y':y,'id':i} for i,x,y in points]})
    def drag(dx):
        x,y=center()
        touch('touchStart',[(0,x,y)])
        for d in [dx/3,dx*2/3,dx]:
            touch('touchMove',[(0,x+d,y)])
        touch('touchEnd',[])
    first=canvas.get_attribute('data-window-start')
    last=canvas.get_attribute('data-window-end')
    original=canvas.evaluate('el=>el.toDataURL()')
    # Even the first swipe from a fully visible window must change the chart.
    drag(60)
    expect(canvas).to_have_attribute('data-window-count','41')
    assert canvas.get_attribute('data-window-end')<last
    assert canvas.evaluate('el=>el.toDataURL()')!=original
    page.locator('#candleReset').click()
    expect(canvas).to_have_attribute('data-window-count','61')
    page.locator('#candleZoomIn').click()
    expect(canvas).to_have_attribute('data-window-count','44')
    canvas.scroll_into_view_if_needed()
    x,y=center()
    touch('touchStart',[(0,x-30,y),(1,x+30,y)])
    for d in [40,50,60]:
        touch('touchMove',[(0,x-d,y),(1,x+d,y)])
    touch('touchEnd',[])
    expect(canvas).to_have_attribute('data-window-count','22')
    start=canvas.get_attribute('data-window-start')
    drag(45)
    assert canvas.get_attribute('data-window-start')<start
    start=canvas.get_attribute('data-window-start')
    drag(-45)
    assert canvas.get_attribute('data-window-start')>start
    # Native pinch inward increases visible candles again.
    x,y=center()
    touch('touchStart',[(0,x-60,y),(1,x+60,y)])
    for d in [50,40,30]:
        touch('touchMove',[(0,x-d,y),(1,x+d,y)])
    touch('touchEnd',[])
    expect(canvas).to_have_attribute('data-window-count','44')
    page.locator('#candleZoomOut').click()
    expect(canvas).to_have_attribute('data-window-count','61')
    expect(page.locator('#chartWindowCount')).to_contain_text('61 / 61봉')
    page.locator('#candleReset').click()
    expect(canvas).to_have_attribute('data-window-count','61')
    session.detach()
    assert calls==[{'symbol':['089860.KS'],'day':['2026-12-03']}]
    page.unroute('**/api/chart/signal-date?**')
    page.unroute('**/api/research/signal-search?**')

    open_view(page, 'home')
    page.locator('[data-open-results="fullMarketMenu"]').first.click()
    expect(page.locator('#v6FullResults')).to_be_visible()
    expect(page.locator('#v6PatternResults')).to_be_hidden()
    open_view(page, 'home')
    page.locator('[data-open-results="patternMenu"]').first.click()
    expect(page.locator('#v6PatternResults')).to_be_visible()
    expect(page.locator('#v6FullResults')).to_be_hidden()


def shared_data_status(page):
    calls=[]
    fail={'value':False}
    config_calls=[]
    def configuration(route):
        config_calls.append(route.request.url)
        route.fulfill(json={'kis_configured':True,'krx_configured':False,'fsc_configured':True,'dart_configured':False,'real_orders':False,'server_time_utc':'2026-12-06T17:00:00Z'})
    page.route('**/api/status',configuration)
    def dashboard(route):
        calls.append(route.request.url)
        if fail['value']:
            route.fulfill(status=503,json={'detail':'fixture unavailable'})
            return
        route.fulfill(json={'version':'NOVA-AAE-DASHBOARD-V1','queried_at':'2026-12-07T02:00:00+09:00','orders_enabled':False,'training_started':False,'live_promotion_authorized':False,'live_rollback_authorized':False,'collection':{'physical_delete_enabled':False,'stock_latest_reported':'20261203','etf_latest_reported':None,'stock_rows':16629,'etf_rows':0,'etf_table_present':True,'latest_eligible_day':'20261204','stock_missing':['20261204'],'etf_missing':['20261126']},'strategies':[],'prospective_receipt_days':0})
    page.route('**/api/research/aae-dashboard',dashboard)
    open_view(page,'home')
    page.locator('#novaConnectionPanel summary').click()
    assert not config_calls
    page.locator('#novaConnectionRefresh').click()
    expect(page.locator('#novaConnectionProviders')).to_contain_text('설정됨 · 호출 미검증')
    assert len(config_calls)==1
    page.locator('#homeAaeStatus summary').click()
    assert not calls
    page.locator('#homeAaeStatus [data-aae-refresh]').click()
    expect(page.locator('#homeAaeStatus [data-aae-summary]')).to_contain_text('2026-12-03')
    assert len(calls)==1
    expect(page.locator('#novaConnectionDb')).to_contain_text('연구 DB 읽기 성공')
    open_view(page,'recommendations')
    page.locator('#recommendAaeStatus summary').click()
    expect(page.locator('#recommendAaeStatus [data-aae-summary]')).to_contain_text('2026-12-03')
    assert len(calls)==1
    fail['value']=True
    page.locator('#recommendAaeStatus [data-aae-refresh]').click()
    expect(page.locator('#recommendAaeStatus [data-aae-summary]')).to_contain_text('AAE 상태 확인 실패')
    assert len(calls)==2
    assert '2026-12-03' not in page.locator('#homeAaeStatus [data-aae-summary]').text_content()
    page.unroute('**/api/research/aae-dashboard',dashboard)
    page.unroute('**/api/status',configuration)


def navigation_groups(page):
    page.set_viewport_size({'width': 412, 'height': 892})
    open_view(page, 'recommendations')
    page.locator('[data-v6-recommend-target="patternMenu"]').click()
    open_view(page, 'home')
    open_view(page, 'recommendations')
    expect(page.locator('#patternMenu')).to_be_visible()
    open_view(page, 'home')
    page.locator('#goldHero [data-gold="signals"]').click()
    expect(page.locator('#signalSearchMenu')).to_be_visible()
    for action, target, active in [
        ('evolution', '#paperEvolutionTitle', 'research'),
        ('sector', '#reportMatches', 'research'),
        ('system', '#view-system #novaConnectionPanel', 'more'),
    ]:
        open_view(page, 'more')
        page.locator(f'#v5MoreMenu [data-gold="{action}"]').click()
        expect(page.locator(target)).to_be_visible()
        expect(page.locator('.terminal-nav > .active')).to_have_attribute('data-view', active)
        expect(page.locator('#view-paper')).to_be_hidden()
    open_view(page, 'more')
    page.locator('#v5MoreMenu [data-guide-action="settings"]').click()
    expect(page.locator('#settingsDialog')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.locator('#v5MoreMenu')).to_be_visible()
    open_view(page, 'research')
    page.locator('#researchDirectory [data-gold="forward"]').click()
    expect(page.locator('#forwardPanel')).to_be_visible()
    expect(page.locator('#forwardShadowPanel')).to_be_hidden()
    expect(page.locator('.terminal-nav > .active')).to_have_attribute('data-view', 'research')
    page.locator('#navReturn').click()
    page.locator('#reportSearch').click()
    expect(page.locator('#reportMatches button')).to_have_count(26)
    page.locator('#reportSearch').fill('저장 현황')
    page.locator('#reportMatches button').click()
    expect(page.locator('#receiptRefresh')).to_be_visible()
    assert page.locator('.research-shortcuts').count()==1
    page.locator('#reportSearch').fill('자기진화')
    page.locator('#reportMatches button').click()
    expect(page.locator('#paperEvolutionTitle')).to_be_visible()
    for width,height in [(892,412), (320,700), (1440,960)]:
        page.set_viewport_size({'width':width,'height':height})
        open_view(page, 'more')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert page.locator('#v5MoreMenu button').evaluate_all(
            '(nodes) => nodes.length===7 && nodes.every(n=>n.getBoundingClientRect().height>=44)')
    page.set_viewport_size({'width':412,'height':892})


def research_and_settings(page):
    open_view(page, 'research')
    picker = page.locator('#researchPicker')
    panels = page.locator('#view-research > *').count() - 1
    ids = picker.locator('option').evaluate_all('(nodes) => nodes.map(n => n.value)')
    assert len(ids) == panels + 1 and ids[-1] == 'all', ids
    page.locator('#reportSearch').fill('PPS')
    page.locator('#reportMatches button').first.click()
    expect(picker).to_have_value('ppsResearchPanel')
    for report in ids[:-1]:
        picker.select_option(report)
        panel = page.locator('#' + report)
        if panel.evaluate('element => element.hidden'):
            expect(page.locator('#researchUnavailableText')).to_contain_text('표시할 자료가 없습니다')
            expect(page.locator('#researchUnavailable button')).to_be_visible()
        else:
            expect(panel).to_be_visible()
            expect(page.locator('#researchUnavailable')).to_be_hidden()
    picker.select_option('all')
    assert page.locator('#view-research > .workspace-off').count() == 0
    open_view(page, 'finance')
    page.locator('#view-finance [data-edit-symbol]').click()
    page.locator('#symbolInput').fill('000660.KS')
    page.locator('#searchForm button').click()
    expect(page.locator('#view-finance [data-current-symbol]')).to_contain_text('000660.KS')
    expect(page.locator('#workspaceQuery')).to_be_hidden()
    page.locator('#v5MoreNav').click()
    page.keyboard.press('Escape')
    expect(page.locator('#v5MoreMenu')).to_be_hidden()
    expect(page.locator('#v5MoreNav')).to_be_focused()


def demo_chart(page, output):
    chart_requests = []
    def record_chart(request):
        endpoint = urlparse(request.url)
        if endpoint.path.startswith('/api/chart/'):
            chart_requests.append((endpoint.path, parse_qs(endpoint.query)))
    page.on('request', record_chart)
    open_view(page, 'home')
    page.locator('[data-focus-symbol]').first.click()
    expect(page.locator('#symbolInput')).to_be_focused()
    page.locator('#settingsButton').click()
    page.locator('#sourceSelect').select_option('demo')
    page.locator('#saveSettings').click()
    expect(page.locator('#demoWarning')).to_be_visible(timeout=35000)
    expect(page.locator('#candleCanvas')).to_be_visible()
    expect(page.locator('#candleProvider')).to_be_disabled()
    expect(page.locator('#candleProvider')).to_have_value('analysis')
    expect(page.locator('#candleLiveStatus')).to_contain_text('가상 시세')
    expect(page.locator('#terminalSettings')).to_be_visible()
    expect(page.locator('#candleTimeframe')).to_be_visible()
    for period, label in [('1d','일봉'),('1w','주봉'),('1mo','월봉'),('1y','연봉'),('analysis','분석봉'),('1d','일봉')]:
        page.locator('#candleTimeframe').select_option(period)
        expect(page.locator('#chartEnd')).to_contain_text(label,timeout=15000)
        expect(page.locator('#candleDetails')).to_contain_text('거래량')
    requested_periods = {query['timeframe'][0] for path,query in chart_requests
                         if path == '/api/chart/history' and query.get('source') == ['demo']}
    assert requested_periods == {'1d','1w','1mo','1y'}, chart_requests
    assert all(path not in ('/api/chart/live', '/api/chart/analysis-live')
               and query.get('source') != ['kis'] for path,query in chart_requests), chart_requests
    page.locator('#showHistoricalDate').click()
    expect(page.locator('#historicalDateTitle')).to_be_focused()
    for selector in ('#candleDateGo','#candleDateAsOf','#candleDateLatest'):
        expect(page.locator(selector)).to_be_visible()
    page.locator('#chartExpand').click()
    expect(page.locator('#chartExpand')).to_have_attribute('aria-expanded', 'true')
    page.locator('#chartExpand').click()
    expect(page.locator('#chartExpand')).to_have_attribute('aria-expanded', 'false')
    if output:
        heading = page.locator('#chartPanel .section-title-row').first
        heading.evaluate("node => node.scrollIntoView({block:'start', behavior:'instant'})")
        page.screenshot(path=str(output/'local-demo-chart.png'))
    open_view(page,'backtest')
    expect(page.locator('#directionAccuracy')).to_be_visible()
    expect(page.locator('#backtestWelcome')).to_be_hidden()



def public_chart(page):
    expect(page.locator('#view-home')).to_be_visible()
    page.locator('#goldHero [data-gold="signals"]').click()
    expect(page.locator('#signalSearchMenu')).to_be_visible()
    page.locator('#goldTheme').click()
    expect(page.locator('html')).to_have_attribute('data-theme','light')
    page.locator('#goldTheme').click()
    open_view(page, 'analyze')
    price = page.locator('#terminalPrice')
    expect(page.locator('#terminalSource')).to_have_text('예시 데이터')
    expect(price).to_contain_text('원')
    expect(page.locator('#tradeDecisionPanel')).to_be_hidden()
    initial_price = price.inner_text()
    for period in ('5분', '15분', '1w', '1mo', '1d'):
        key = page.locator(f'[data-terminal-period="{period}"]')
        key.click()
        expect(key).to_have_attribute('aria-pressed', 'true')
        expect(page.locator('#terminalTicker')).to_contain_text(
            {'1d':'일봉', '1w':'주봉', '1mo':'월봉'}.get(period, period))
    expect(price).to_have_text(initial_price)
    page.locator('#signalPrevious').click()
    earlier = page.locator('#terminalTicker').inner_text()
    page.locator('#signalNext').click()
    assert page.locator('#terminalTicker').inner_text() != earlier
    page.locator('#showHistoricalDate').click()
    day = page.locator('#candleDateJump')
    chosen = day.get_attribute('max')
    day.fill(chosen)
    page.locator('#candleDateAsOf').click()
    expect(page.locator('#candleDateStatus')).to_contain_text('이후 0봉')
    page.locator('#candleDateLatest').click()
    expect(page.locator('#candleDateStatus')).to_contain_text('예시 일봉 범위')
    page.locator('#showHistoricalDate').click()
    expect(page.locator('#terminalDate')).to_be_hidden()
    page.locator('#terminalSearch').click()
    expect(page.locator('#symbolInput')).to_be_focused()
    expect(page.locator('[data-mode="1분"]')).to_be_visible()
    page.locator('#symbolInput').press('Escape')
    expect(page.locator('#workspaceQuery')).to_be_hidden()


def connected_chart(page, url, sample):
    # Use the server's synthetic analysis as a schema fixture. Brokerage is never contacted.
    sample = dict(sample)
    symbol = '005930.KS'
    sample.update(symbol=symbol, source='kis', requested_source='kis', is_demo=False, is_stale=False)
    base_chart = sample['chart']
    period_requests, decisions, pps_requests, flow_requests = [], [], [], []
    bad_flow={'value':False}
    strength_requests=[]
    strength_state={'value':'empty'}
    fail_history={'value':False}
    delayed = []
    def analysis(route):
        decisions.append(route.request.url)
        if len(decisions)==1:
            delayed.append(route)
        else:
            route.fulfill(json=sample)
    def history(route):
        p = parse_qs(urlparse(route.request.url).query)['timeframe'][0]
        period_requests.append(p)
        if fail_history['value'] and p=='1w':
            route.fulfill(status=503,json={'detail':'fixture chart outage'})
            return
        route.fulfill(json={'chart':base_chart,'symbol':symbol,'chart_timeframe':p})
    def pps_history(route):
        q=parse_qs(urlparse(route.request.url).query)
        assert q['symbol']==[symbol]
        a,b=q['start'][0],q['end'][0]
        from datetime import date
        assert 0<=(date.fromisoformat(b)-date.fromisoformat(a)).days<370
        pps_requests.append((a,b))
        d=b.replace('-','')
        route.fulfill(json={'version':'NOVA-PPS-DAILY-CHART-V1','status':'AVAILABLE','symbol':symbol,'start':a,'end':b,'source_cutoff':'2026-12-29','covered_days':[d],'rows':[{'day':d,'lanes':['atr'],'score':4,'features':{'p20':.8,'p120':.55,'peer_rs':.8,'atr_pct':.03,'vr':1.2,'dist_atr':.5}}],'research_only':True,'price_verified':False,'orders_enabled':False})
    minute_throttle={'value':False}
    def minutes(route):
        query = parse_qs(urlparse(route.request.url).query)
        p = query['mode'][0]
        assert query.get('history')==['true']
        period_requests.append(p)
        if minute_throttle['value']:
            route.fulfill(status=429,headers={'Retry-After':'60'},json={'detail':'fixture rate limited'})
            return
        if p == '15분':
            route.fulfill(status=503,json={'detail':'local fixture unavailable'})
            return
        bars = [{'date':f'2026-11-10T09:{i*5:02}:00+09:00',
                 'bar':{'open':1100+i,'high':1115+i,'low':1090+i,'close':1110+i,'volume':100+i},
                 'partial':i==4} for i in range(5)]
        route.fulfill(json={'symbol':symbol,'mode':p,'display_only':True,'rows':bars,'session_day':'2026-11-10','previous_session':True,'history_status':'REACHED_OPEN'})
    page.route('**/api/auth/status', lambda route: route.fulfill(json={'authenticated':True,'token_required':True}))
    page.route('**/api/search?**',lambda route:route.fulfill(json={'results':[{'name':'삼성전자','symbol':symbol,'market':'코스피'}]}))
    session_fixture={'calendar_verified':True,'is_open':False,'status':'CLOSED'}
    page.route('**/api/market/session', lambda route:route.fulfill(json=session_fixture))
    page.route('**/api/chart/live?**',lambda route:route.fulfill(json={'available':False,'reason':'fixture no REST bar'}))
    page.route('**/api/analysis?**', analysis)
    page.route('**/api/chart/history?**', history)
    page.route('**/api/research/pps-daily-chart?**', pps_history)
    page.route('**/api/chart/analysis-live?**', minutes)
    def investor_chart(route):
        code=parse_qs(urlparse(route.request.url).query)['symbol'][0]
        flow_requests.append(code)
        route.fulfill(json={'symbol':'000660' if bad_flow['value'] else code,'provider':'kis','unit':'shares','as_of':'20261110',
            'daily':[{'date':'20261110','foreign':150,'institution':-50},
                     {'date':'20261109','foreign':0,'institution':None},
                     {'date':'20261106','foreign':-100,'institution':80}]})
    page.route('**/api/market/flows?**',investor_chart)
    def strength_chart(route):
        strength_requests.append(parse_qs(urlparse(route.request.url).query)['symbol'][0])
        q=dict(symbol='005930.KS',provider='KIWOOM',research_only=True,signal_authorized=False,orders_enabled=False,provider_calls=0)
        if strength_state['value']=='empty':q.update(state='NO_EVIDENCE',series=[])
        else:
            q.update(state='STORED_RESEARCH_ONLY',integrity_verified=True,asof='2026-11-10',
                     observed_at='2026-11-11T08:00:00+09:00',stored_at='2026-11-11T08:00:01+09:00',
                     series=[dict(day=f'2026-11-{d:02}',native_strength=str(100+i)) for i,d in enumerate((4,5,6,9,10))])
            if strength_state['value']=='bad':q['symbol']='000660.KS'
            if strength_state['value']=='kq_ready':
                q['symbol']='247540.KQ'
                q['supplement']=[dict(kind='investor',text='투자자 수급 · 2026-11-10 · 원천 수량')]
        route.fulfill(json=q)
    page.route('**/api/research/kiwoom-strength-chart?**',strength_chart)
    # Fully mocked browser WebSocket; no actual broker traffic or credentials.
    sockets=[];status_requests=[]
    def chart_status(route):
        status_requests.append(route.request.url)
        route.fulfill(json={'enabled':True})
    page.route('**/api/realtime/kiwoom/chart-status',chart_status)
    def chart_socket(ws):
        sockets.append(ws)
        ws.send(json.dumps({'type':'registered','symbol':symbol}))
    page.route_web_socket('**/api/realtime/kiwoom/chart-stream?**',chart_socket)
    # Isolate existing periodic REST quote from local server's shared limit.
    # No brokerage keys or actual provider traffic in this browser fixture.
    page.route('**/api/market/quote?**',lambda route:route.fulfill(json={
        'symbol':parse_qs(urlparse(route.request.url).query)['symbol'][0],
        'price':1114,'change':10,'change_pct':0.9,'trade_time_kst':'15:30:00',
        'retrieved_at':'2026-11-10T15:31:00+09:00','realtime_stream':False}))
    page.add_init_script("localStorage.setItem('nova4-chart-timeframe','15분')")
    page.goto(url,wait_until='domcontentloaded')
    expect(page.locator('#terminalSource')).to_contain_text('시세 조회 중')
    expect(page.locator('#goldLatest')).to_be_hidden()
    open_view(page,'analyze')
    page.locator('[data-terminal-period="1w"]').click()
    page.locator('[data-terminal-period="1d"]').click()
    expect(page.locator('#candleTimeframe')).to_have_value('1d')
    expect(page.locator('#terminalNotice')).to_contain_text('일봉 선택')
    assert not period_requests and len(delayed)==1
    delayed.pop().fulfill(json=sample)
    expect(page.locator('#terminalTicker')).to_contain_text('005930 · KOSPI')
    expect(page.locator('#terminalTicker')).to_contain_text('일봉')
    assert '15분' not in period_requests and '1w' not in period_requests
    open_view(page,'home')
    expect(page.locator('#goldLatest')).to_be_visible()
    open_view(page,'analyze')
    expect(page.locator('#terminalName')).to_have_text('삼성전자')
    expect(page.locator('#terminalGuest')).to_be_hidden()
    expect(page.locator('#authBadge')).to_have_attribute('data-state','authenticated')
    expect(page.locator('#authBadgeText')).to_have_text('로그인 완료')
    page.locator('#terminalWatch').click()
    expect(page.locator('#terminalWatch')).to_have_attribute('aria-pressed','true')
    for p in ('1w','1mo','5분'):
        page.locator(f'[data-terminal-period="{p}"]').click()
        expect(page.locator(f'[data-terminal-period="{p}"]')).to_have_attribute('aria-pressed','true')
        expect(page.locator('#terminalTicker')).to_contain_text({'1w':'주봉','1mo':'월봉','5분':'5분'}[p])
    expect(page.locator('#terminalNotice')).to_contain_text('직전 거래일')
    expect(page.locator('#terminalPrice')).to_have_text('1,114원')
    expect(page.locator('#terminalSource')).to_have_text('미완성 봉')
    page.locator('[data-terminal-period="15분"]').click()
    expect(page.locator('#terminalNotice')).to_contain_text('503')
    expect(page.locator('#terminalPrice')).to_have_text('—')
    page.locator('[data-terminal-period="1d"]').click()
    expect(page.locator('#terminalTicker')).to_contain_text('일봉')
    expect(page.locator('#terminalPrice')).to_contain_text('원')
    expect(page.locator('#ppsChartStatus')).to_contain_text('PPS 날짜 신호 1건',timeout=15000)
    expect(page.locator('#legacyBuyOverlay')).not_to_be_checked()
    expect(page.locator('#legacySellOverlay')).not_to_be_checked()
    expect(page.locator('#fiveCoreOverlay')).to_be_checked()
    assert pps_requests, 'Ordinary daily chart must request verified PPS history'
    assert not flow_requests, 'New investor graph must be manual only'
    prior_prices=list(period_requests)
    page.locator('#chartLoadFlowGraph').click()
    expect(page.locator('#chartFlowGraphStatus')).to_contain_text('005930 · KIS · 기준 2026-11-10')
    expect(page.locator('#chartFlowGraph rect')).to_have_count(5)
    expect(page.locator('#chartFlowRows tr')).to_have_count(3)
    expect(page.locator('#chartFlowGraph rect[data-day="20261109"][data-investor="foreign"]')).to_have_count(1)
    expect(page.locator('#chartFlowGraph rect[data-day="20261109"][data-investor="institution"]')).to_have_count(0)
    assert flow_requests==['005930'] and period_requests==prior_prices and len(decisions)==1
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    bad_flow['value']=True
    page.locator('#chartLoadFlowGraph').click()
    expect(page.locator('#chartFlowGraphStatus')).to_contain_text('수급 자료 미확인')
    expect(page.locator('#chartFlowGraph rect')).to_have_count(0)
    expect(page.locator('#chartFlowRows tr')).to_have_count(0)
    assert flow_requests==['005930','005930']
    assert not strength_requests, 'Strength chart must be manual only'
    page.locator('#chartLoadStrength').click()
    expect(page.locator('#chartStrengthStatus')).to_contain_text('실제 저장 증거 없음')
    expect(page.locator('#chartStrengthGraph circle')).to_have_count(0)
    strength_state['value']='ready'
    page.locator('#chartLoadStrength').click()
    expect(page.locator('#chartStrengthStatus')).to_contain_text('기준 2026-11-10')
    expect(page.locator('#chartStrengthGraph circle')).to_have_count(5)
    strength_state['value']='bad'
    page.locator('#chartLoadStrength').click()
    expect(page.locator('#chartStrengthStatus')).to_contain_text('저장 증거 미확인')
    expect(page.locator('#chartStrengthGraph circle')).to_have_count(0)
    assert strength_requests==['005930']*3 and period_requests==prior_prices and len(decisions)==1
    # Run in the fixture owning the route, not the unrelated independent-search test.
    page.evaluate("window.NOVAFlow.chartSymbolChanged('247540.KQ')")
    expect(page.locator('#chartLoadStrength')).to_be_enabled()
    strength_state['value']='ready'
    page.evaluate("window.NOVAFlow.loadStrength('247540.KQ')")
    expect(page.locator('#chartStrengthStatus')).to_contain_text('저장 증거 미확인')
    assert strength_requests[-1]=='247540.KQ' and len(decisions)==1
    strength_state['value']='kq_ready'
    page.evaluate("window.NOVAFlow.loadStrength('247540.KQ')")
    expect(page.locator('#chartStrengthStatus')).to_contain_text('247540')
    expect(page.locator('#chartStrengthGraph circle')).to_have_count(5)
    expect(page.locator('#chartKiwoomSummary')).to_contain_text('투자자 수급')
    assert strength_requests[-2:]==['247540.KQ','247540.KQ'] and len(decisions)==1
    page.evaluate("window.NOVAFlow.chartSymbolChanged('005930.KS')")
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.locator('#ppsChartOverlay').uncheck(force=True)
    expect(page.locator('#ppsChartStatus')).to_have_text('PPS 표시 꺼짐')
    page.locator('#ppsChartOverlay').check(force=True)
    expect(page.locator('#ppsChartStatus')).to_contain_text('PPS 날짜 신호 1건')
    before=list(period_requests)
    page.locator('#tvCompareOpen').click()
    expect(page.locator('#tvCompareStatus')).to_have_attribute('data-state','ready',timeout=15000)
    expect(page.locator('#tvCompareChart canvas').first).to_be_visible()
    assert_dialog_fits(page,'#tvCompareDialog')
    assert before==period_requests, 'Compare chart must not request new prices'
    page.locator('#tvCompareClose').click()
    expect(page.locator('#tvCompareDialog')).to_be_hidden()
    expect(page.locator('#terminalPrice')).to_contain_text('원')
    fail_history['value']=True
    page.locator('[data-terminal-period="1w"]').click()
    expect(page.locator('#candleStatus')).to_contain_text('이전 조회 봉 유지 · 최신 확인 실패')
    expect(page.locator('#terminalPrice')).to_contain_text('원')
    fail_history['value']=False
    page.locator('[data-terminal-period="1w"]').click()
    expect(page.locator('#candleStatus')).to_contain_text('신호 계산과 분리')
    assert {'5분','15분','1w','1mo','1d'}.issubset(period_requests)
    minute_throttle['value']=True
    page.locator('[data-terminal-period="5분"]').click()
    expect(page.locator('#terminalNotice')).to_contain_text('HTTP 429')
    before=list(period_requests)
    page.locator('[data-terminal-period="15분"]').click()
    expect(page.locator('#terminalNotice')).to_contain_text('초 후')
    assert before==period_requests, 'Retry-After must suppress duplicate manual calls'
    assert len(decisions)==1, 'Display period controls must not run a new stock decision'

    # Run the virtual-time/automatic stream scenario last, so its mocked
    # open-session state cannot interfere with existing chart controls.
    from datetime import datetime,timedelta,timezone
    from zoneinfo import ZoneInfo
    # Pin a date after the fixture's latest completed candle, independent of CI date.
    kst=ZoneInfo('Asia/Seoul')
    fixture_day=max(datetime.now(kst).date(),datetime.fromisoformat(str(base_chart['dates'][-1])[:10]).date())+timedelta(days=1)
    fixed=datetime.combine(fixture_day,datetime.min.time(),tzinfo=kst).replace(hour=11,second=3)
    minute_throttle['value']=False
    page.locator('[data-terminal-period="1d"]').click()
    expect(page.locator('#terminalTicker')).to_contain_text('일봉')
    expect(page.locator('#ppsChartStatus')).to_contain_text('PPS 날짜 신호 1건')
    page.clock.set_fixed_time(fixed)
    assert not sockets and not status_requests, 'Closed market must not request a socket'
    session_fixture.update(is_open=True,status='OPEN',day=fixture_day.isoformat(),as_of=fixed.isoformat())
    page.evaluate("window.NOVACandles.selectPeriod(true)")
    expect(page.locator('#kiwoomChartState')).to_contain_text('구독 승인')
    expect(page.locator('#kiwoomChartToggle')).to_have_count(0)
    assert len(sockets)==1 and len(status_requests)==1
    prior_prices=list(period_requests)
    old_price=page.locator('#terminalPrice').inner_text()
    event=dict(type='daily_partial',symbol='000660.KS',day=fixture_day.isoformat(),
        trade_time=(fixed-timedelta(seconds=1)).isoformat(),observed_at=fixed.isoformat(),
        bar=dict(open=1234000,high=1235000,low=1233000,close=1234567,volume=10000),
        source='KIWOOM_0B_KRX',partial=True,display_only=True,orders_enabled=False,signal_authorized=False)
    sockets[0].send(json.dumps(event))
    expect(page.locator('#terminalPrice')).to_have_text(old_price)
    event['symbol']=symbol
    sockets[0].send(json.dumps(event))
    expect(page.locator('#terminalPrice')).to_have_text('1,234,567원')
    expect(page.locator('#terminalSource')).to_have_text('키움 KRX · 미완성 봉')
    expect(page.locator('#kiwoomChartState')).to_contain_text('분석 미반영')
    assert len(decisions)==1 and prior_prices==period_requests
    sockets[0].send(json.dumps({'type':'complete'}))
    expect(page.locator('#terminalPrice')).to_have_text(old_price)
    expect(page.locator('#kiwoomChartState')).to_contain_text('KIS REST 유지')
    assert len(sockets)==1, 'No automatic reconnect after bounded trial'
    session_fixture.update(is_open=False,status='CLOSED')
    page.clock.set_fixed_time(datetime.now(timezone.utc))
    # Switching symbols in a secondary tab must never relabel the old analysis.
    page.locator('#stockTabs [data-stock="analysis"]').click()
    expect(page.locator('#v6SignalLabel')).to_be_visible()
    expect(page.locator('#candleCanvas')).to_be_hidden()
    page.route('**/api/fundamentals?**',lambda r:r.fulfill(status=503,json={'detail':'fixture'}))
    open_view(page,'finance')
    page.locator('#view-finance [data-edit-symbol]').click()
    page.locator('#symbolInput').fill('000660.KS')
    page.locator('#searchForm button').click()
    open_view(page,'analyze')
    expect(page.locator('#stockPrompt')).to_contain_text('000660.KS')
    expect(page.locator('#stockPrompt')).to_be_visible()
    expect(page.locator('#chartPanel')).to_be_hidden()
    open_view(page,'backtest')
    expect(page.locator('#backtestWelcome')).to_be_visible()
    expect(page.locator('#directionAccuracy')).to_be_hidden()
    assert len(decisions)==1

def assert_dialog_fits(page, selector):
    # A viewport change can be delivered one animation frame after set_viewport_size.
    page.wait_for_function("""selector => {
        const d=document.querySelector(selector), r=d.getBoundingClientRect();
        return d.open && r.width>0 && r.height>0 && r.left>=-1 && r.top>=-1 &&
               r.right<=innerWidth+1 && r.bottom<=innerHeight+1;
    }""",arg=selector,timeout=3000)

def onboarding(browser, mobile, url, errors):
    page=browser.new_page(**mobile)
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    logged={'value':False}
    requests=[]
    page.route('**/api/auth/status',lambda route:route.fulfill(json={'authenticated':logged['value'],'token_required':True}))
    page.route('**/api/analysis?**',lambda route:route.fulfill(status=503,json={'detail':'fixture'}))
    def login(route):
        data=route.request.post_data_json
        requests.append(data['token']=='fixture-onboarding-only')
        if not requests[-1]:
            route.fulfill(status=401,json={'detail':'토큰 불일치'})
            return
        logged['value']=True
        route.fulfill(json={'authenticated':True})
    page.route('**/api/auth/login',login)
    page.goto(url,wait_until='domcontentloaded')
    expect(page.locator('#onboardToken')).to_be_visible()
    expect(page.locator('#onboardGuide')).to_be_hidden()
    expect(page.locator('#onboardTokenSteps')).to_be_visible()
    expect(page.locator('#onboardTokenOpenSettings')).to_be_hidden()
    expect(page.locator('#onboardTokenSteps')).to_contain_text('서버 접근 토큰 설정하기')
    for width,height in ((320,480),(384,832),(1366,768)):
        page.set_viewport_size({'width':width,'height':height})
        assert_dialog_fits(page,'#onboardToken')
    page.set_viewport_size({'width':384,'height':832})
    page.locator('#onboardTokenSettings').click()
    expect(page.locator('#tokenInput')).to_be_focused()
    page.locator('#tokenInput').fill('wrong-fixture')
    page.locator('#saveSettings').click()
    expect(page.locator('#saveSettings')).to_be_enabled()
    expect(page.locator('#settingsDialog')).to_be_visible()
    expect(page.locator('#onboardGuide')).to_be_hidden()
    page.locator('#tokenInput').fill('fixture-onboarding-only')
    page.locator('#saveSettings').click()
    expect(page.locator('#onboardGuide')).to_be_visible()
    expect(page.locator('#settingsDialog')).to_be_hidden()
    assert requests==[False,True]
    assert page.evaluate("!JSON.stringify(localStorage).includes('fixture-onboarding-only')")
    page.set_viewport_size({'width':320,'height':480})
    assert_dialog_fits(page,'#onboardGuide')
    page.locator('#onboardGuideNever').check()
    page.locator('#onboardGuideStart').click()
    expect(page.locator('#onboardGuide')).to_be_hidden()
    page.reload(wait_until='domcontentloaded')
    expect(page.locator('#authBadge')).to_have_attribute('data-state','authenticated')
    expect(page.locator('#onboardToken')).to_be_visible()
    expect(page.locator('#onboardTokenDay')).not_to_be_checked()
    page.locator('#onboardTokenClose').click()
    expect(page.locator('#onboardGuide')).to_be_hidden()
    open_view(page,'guide')
    page.locator('#showQuickGuide').click()
    expect(page.locator('#onboardGuide')).to_be_visible()
    page.locator('#onboardGuideDetails').click()
    expect(page.locator('#guideTitle')).to_be_visible()
    page.locator('#showTokenGuide').click()
    expect(page.locator('#onboardToken')).to_be_visible()
    page.locator('#onboardTokenClose').click()
    expect(page.locator('#onboardToken')).to_be_hidden()
    page.close()
    # Existing signed-in device, including devices marked as completed in v1.
    existing=browser.new_page(**mobile)
    existing.on('pageerror',lambda exc:errors.append(str(exc)))
    existing.add_init_script("localStorage.setItem('nova3-config',JSON.stringify({source:'kis',mode:'스윙',cost:15,auto:false}));localStorage.setItem('nova-onboard-v1-seen','1')")
    signed_in={'value':True}
    login_posts=[]
    existing.route('**/api/auth/status',lambda route:route.fulfill(json={'authenticated':signed_in['value'],'token_required':True}))
    existing.route('**/api/auth/login',lambda route:(login_posts.append(1),route.fulfill(status=500,json={'detail':'unexpected login'})))
    existing.route('**/api/analysis?**',lambda route:route.fulfill(status=503,json={'detail':'fixture'}))
    existing.goto(url,wait_until='domcontentloaded')
    expect(existing.locator('#onboardToken')).to_be_visible()
    expect(existing.locator('#onboardTokenStatus')).to_contain_text('토큰을 다시 입력할 필요가 없습니다')
    expect(existing.locator('#onboardGuide')).to_be_hidden()
    expect(existing.locator('#onboardTokenSettings')).to_have_text('로그인 완료 · 다음 안내')
    expect(existing.locator('#onboardTokenSteps')).to_be_hidden()
    expect(existing.locator('#onboardTokenOpenSettings')).to_be_visible()
    expect(existing.locator('#onboardTokenIntro')).to_contain_text('현재 로그인 상태')
    existing.locator('#onboardTokenOpenSettings').click()
    expect(existing.locator('#tokenInput')).to_be_focused()
    expect(existing.locator('#onboardToken')).to_be_hidden()
    existing.evaluate("document.getElementById('settingsDialog').close()")
    expect(existing.locator('#onboardGuide')).to_be_visible()
    expect(existing.locator('#settingsDialog')).to_be_hidden()
    existing.locator('#onboardGuideStart').click()
    existing.reload(wait_until='domcontentloaded')
    expect(existing.locator('#authBadge')).to_have_attribute('data-state','authenticated')
    expect(existing.locator('#onboardToken')).to_be_visible()
    expect(existing.locator('#onboardTokenDay')).not_to_be_checked()
    expect(existing.locator('#onboardTokenSettings')).to_have_text('NOVA 이용하기')
    expect(existing.locator('#onboardTokenOpenSettings')).to_be_visible()
    expect(existing.locator('#onboardTokenLater')).to_have_text('닫기')
    for selector in ('#onboardTokenStatus','#onboardTokenLater','#onboardTokenOpenSettings'):
        assert existing.locator(selector).evaluate("""el => { const c=getComputedStyle(el);const rgb=c.color.match(/\\d+/g).map(Number);return Math.min(...rgb.slice(0,3))>=190 && Number(c.opacity)===1; }""")
    existing.locator('#onboardTokenDay').check()
    assert existing.evaluate("Number(localStorage.getItem('nova-token-guide-hidden-until-v1'))-Date.now() > 86390000")
    existing.locator('#onboardTokenSettings').click()
    expect(existing.locator('#onboardGuide')).to_be_hidden()
    existing.reload(wait_until='domcontentloaded')
    expect(existing.locator('#authBadge')).to_have_attribute('data-state','authenticated')
    expect(existing.locator('#onboardToken')).to_be_hidden()
    expect(existing.locator('#onboardGuide')).to_be_hidden()
    open_view(existing,'guide')
    existing.locator('#showTokenGuide').click()
    expect(existing.locator('#onboardTokenDay')).to_be_checked()
    existing.locator('#onboardTokenDay').uncheck()
    assert existing.evaluate("localStorage.getItem('nova-token-guide-hidden-until-v1')===null")
    existing.locator('#onboardTokenDay').check()
    existing.locator('#onboardTokenClose').click()
    existing.evaluate("localStorage.setItem('nova-token-guide-hidden-until-v1',String(Date.now()-1))")
    assert not login_posts
    signed_in['value']=False
    existing.reload(wait_until='domcontentloaded')
    expect(existing.locator('#onboardToken')).to_be_visible()
    expect(existing.locator('#onboardTokenSettings')).to_have_text('서버 접근 토큰 설정하기')
    expect(existing.locator('#onboardTokenStatus')).to_be_hidden()
    expect(existing.locator('#onboardTokenSteps')).to_be_visible()
    expect(existing.locator('#onboardTokenOpenSettings')).to_be_hidden()
    expect(existing.locator('#onboardTokenDay')).not_to_be_checked()
    existing.locator('#onboardTokenLater').click()
    expect(existing.locator('#onboardGuide')).to_be_hidden()
    existing.close()
    # New public device needs only the quick guide; skipping does not authorize.
    public=browser.new_page(**mobile)
    public.on('pageerror',lambda exc:errors.append(str(exc)))
    public.route('**/api/auth/status',lambda route:route.fulfill(json={'authenticated':True,'token_required':False}))
    public.goto(url,wait_until='domcontentloaded')
    expect(public.locator('#onboardGuide')).to_be_visible()
    expect(public.locator('#onboardToken')).to_be_hidden()
    public.locator('#onboardGuideStart').click()
    public.close()
    offline=browser.new_page(**mobile)
    offline.on('pageerror',lambda exc:errors.append(str(exc)))
    offline.route('**/api/auth/status',lambda route:route.fulfill(status=503,json={'detail':'fixture unavailable'}))
    offline.goto(url,wait_until='domcontentloaded')
    expect(offline.locator('#authBadge')).to_have_attribute('data-state','unknown')
    expect(offline.locator('#onboardToken')).to_be_hidden()
    expect(offline.locator('#onboardGuide')).to_be_hidden()
    offline.close()



def paper_account(browser,mobile,url,errors):
    page=browser.new_page(**mobile)
    page.add_init_script("localStorage.setItem('nova-onboard-v2-seen','1');localStorage.setItem('nova-token-guide-hidden-until-v1',String(Date.now()+86400000))")
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    page.route('**/api/auth/status',lambda route:route.fulfill(json={'authenticated':True,'token_required':False}))
    page.route('**/api/analysis?**',lambda route:route.fulfill(status=503,json={'detail':'fixture'}))
    page.goto(url,wait_until='domcontentloaded')
    open_view(page,'paper')
    expect(page.locator('#view-paper')).to_be_visible()
    expect(page.locator('#results')).to_be_hidden()
    assert page.evaluate("typeof navigator.locks?.request==='function'")
    page.locator('#paperCreate').click()
    expect(page.locator('#paperCash')).to_have_text('10,000,000원')
    page.on('dialog',lambda d:d.accept())
    page.locator('#paperSymbol').fill('005930.KS')
    page.locator('#paperPrice').fill('100000')
    page.locator('#paperQty').fill('10')
    page.locator('#paperExecute').click()
    expect(page.locator('#paperCash')).to_have_text('8,998,500원')
    expect(page.locator('#paperPositions tr')).to_have_count(1)
    page.locator('#paperType').select_option('mark')
    page.locator('#paperPrice').fill('110000')
    page.locator('#paperExecute').click()
    expect(page.locator('#paperUnrealized')).to_have_text('98,500원')
    page.locator('#paperType').select_option('sell')
    page.locator('#paperQty').fill('10')
    page.locator('#paperExecute').click()
    expect(page.locator('#paperRealized')).to_have_text('96,850원')
    expect(page.locator('#paperPositions tr')).to_have_count(0)
    page.reload(wait_until='domcontentloaded')
    open_view(page,'paper')
    expect(page.locator('#paperEquity')).to_have_text('10,096,850원')
    expect(page.locator('#paperHistory tr')).to_have_count(3)
    for width,height in ((320,480),(384,832),(1366,768)):
        page.set_viewport_size({'width':width,'height':height})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.close()


def paper_cloud_fixture(browser,mobile,url,errors):
    page=browser.new_page(**mobile)
    page.add_init_script("localStorage.setItem('nova-onboard-v2-seen','1');localStorage.setItem('nova-token-guide-hidden-until-v1',String(Date.now()+86400000))")
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    page.route('**/api/auth/status',lambda route:route.fulfill(json={'authenticated':True,'token_required':False}))
    page.route('**/api/analysis?**',lambda route:route.fulfill(status=503,json={'detail':'fixture'}))
    calls=[]
    owner='fixture-only-owner-secret-0123456789'
    def state(version=0):
        return dict(virtual_only=True,orders_enabled=False,version=version,cash=10000000-version*100,positions={},equity=10000000,realized=0,unrealized=0,fees=0,return_pct=0)
    def route(r):
        req=r.request
        assert req.headers.get('x-nova-paper-token')==owner
        calls.append((req.method,req.url,req.post_data_json if req.method=='POST' else None))
        if req.url.endswith('/evolution/feedback'):
            assert req.method=='GET'
            r.fulfill(json={'state':'NO_RESEARCH_ARTIFACT'})
        elif req.method=='GET':r.fulfill(json=dict(virtual_only=True,orders_enabled=False,state=state(),recent_events=[]))
        elif len(calls)==2:r.fulfill(status=503,json={'detail':'PAPER_STORAGE_UNAVAILABLE'})
        else:r.fulfill(json=state(1))
    page.route('**/api/paper-cloud/**',route)
    page.goto(url,wait_until='domcontentloaded')
    open_view(page,'paper')
    assert not calls
    page.locator('#paperCloudToken').fill(owner)
    page.locator('#paperCloudOpen').click()
    expect(page.locator('#paperCloudCash')).to_have_text('10,000,000원')
    assert page.locator('#paperCloudToken').input_value()==''
    assert page.evaluate("(s)=>!JSON.stringify(localStorage).includes(s)&&!JSON.stringify(sessionStorage).includes(s)",owner)
    page.on('dialog',lambda d:d.accept())
    page.locator('#paperCloudSymbol').fill('005930.KS')
    page.locator('#paperCloudPrice').fill('100')
    page.locator('#paperCloudSubmit').click()
    expect(page.locator('#paperCloudRetry')).to_be_visible()
    expect(page.locator('#paperCloudSubmit')).to_be_disabled()
    page.locator('#paperCloudRetry').click()
    expect(page.locator('#paperCloudCash')).to_have_text('9,999,900원')
    assert len(calls)==3 and calls[1][2]==calls[2][2]
    page.locator('#paperCloudLock').click()
    expect(page.locator('#paperCloudAccount')).to_be_hidden()
    expect(page.locator('#paperCloudCash')).to_have_text('—')
    open_view(page,'research')
    page.locator('#researchDirectory [data-gold=evolution]').click()
    expect(page.locator('#paperEvolutionSync')).to_be_disabled()
    page.locator('#evolutionOwner').fill(owner)
    page.locator('#paperEvolutionSync').click()
    expect(page.locator('#paperEvolutionSyncStatus')).to_have_text('연구 보고서 없음')
    assert len(calls)==4 and page.locator('#evolutionOwner').input_value()==''
    expect(page.locator('#paperEvolutionSync')).to_be_disabled()
    page.locator('#evolutionOwner').fill(owner)
    open_view(page,'paper')
    expect(page.locator('#evolutionOwner')).to_have_value('')
    expect(page.locator('#paperCloudAccount')).to_be_hidden()
    assert page.evaluate("(s)=>!JSON.stringify(localStorage).includes(s)&&!JSON.stringify(sessionStorage).includes(s)",owner)
    page.close()

def main():
    url = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8765/'
    if urlparse(url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        raise ValueError('This fixture-based test uses a local server.')
    output = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv('NOVA_TEST_CHROMIUM'))
        mobile = dict(locale='ko-KR', timezone_id='Asia/Seoul', has_touch=True,
                      viewport={'width':384,'height':832}, service_workers='block', reduced_motion='reduce')
        errors = []
        fixture_client=playwright.request.new_context()
        response=fixture_client.get(url.rstrip('/')+'/api/analysis',params={'symbol':'DEMO','source':'demo','mode':'스윙'})
        assert response.ok, f'Synthetic analysis fixture unavailable: HTTP {response.status}'
        sample=response.json()
        assert 'chart' in sample, 'Synthetic analysis schema missing chart'
        fixture_client.dispose()
        onboarding(browser,mobile,url,errors)
        paper_account(browser,mobile,url,errors)
        paper_cloud_fixture(browser,mobile,url,errors)
        demo = browser.new_page(**mobile)
        demo.add_init_script("localStorage.setItem('nova-onboard-v2-seen','1');localStorage.setItem('nova-token-guide-hidden-until-v1',String(Date.now()+86400000))")
        demo.on('pageerror', lambda exc: errors.append(str(exc)))
        demo.goto(url, wait_until='domcontentloaded')
        demo_chart(demo, output)
        demo.close()
        page = browser.new_page(**mobile)
        page.add_init_script("localStorage.setItem('nova-onboard-v2-seen','1');localStorage.setItem('nova-token-guide-hidden-until-v1',String(Date.now()+86400000))")
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.goto(url, wait_until='domcontentloaded')
        public_chart(page)
        responsive_routes(page)
        independent_searches(page)
        shared_data_status(page)
        navigation_groups(page)
        research_and_settings(page)
        connected = browser.new_page(**mobile)
        connected.add_init_script("localStorage.setItem('nova-onboard-v2-seen','1');localStorage.setItem('nova-token-guide-hidden-until-v1',String(Date.now()+86400000))")
        connected.on('pageerror', lambda exc: errors.append(str(exc)))
        connected_chart(connected, url, sample)
        assert not errors, errors
        browser.close()
    print(json.dumps({'route_viewports':54,'independent_profiles':2,'report_picker':'all reports',
                      'demo_chart':'passed','public_chart':'passed','authenticated_fixture':'passed','onboarding':'passed','uncaught_errors':0}))


if __name__ == '__main__':
    main()
