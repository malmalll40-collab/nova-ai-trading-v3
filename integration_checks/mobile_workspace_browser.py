"""Run against a local NOVA server with Playwright Chromium, without brokerage or DB keys."""
import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright, expect


def open_view(page, name):
    button = page.locator(f'[data-view="{name}"]')
    if not button.is_visible():
        page.locator('#v5MoreNav').click()
    button.click()
    expect(button).to_have_attribute('aria-current', 'page')


def responsive_routes(page):
    routes = {
        'home': '#v6HomeTitle', 'analyze': '#symbolInput',
        'recommendations': '#recommendTitle', 'watchlist': '#watchList',
        'research': '#researchPicker', 'finance': '#financeStatus',
        'news': '#newsTitle', 'guide': '#guideTitle', 'backtest': '#backtestWelcome',
    }
    for width in (320, 360, 384, 412, 768, 1366):
        page.set_viewport_size({'width': width, 'height': 832})
        for name, selector in routes.items():
            open_view(page, name)
            expect(page.locator(selector)).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, name)
        assert page.locator('.v6-five-nav > button').evaluate_all(
            '(buttons) => buttons.every(b => b.getBoundingClientRect().height >= 44)'
        )
    page.set_viewport_size({'width': 384, 'height': 832})


def independent_searches(page):
    jobs = {p: {'status': 'idle', 'fsc_configured': True, 'krx_configured': True}
            for p in ('full', 'pattern')}
    posted = []

    def scanner(route):
        path = urlparse(route.request.url).path
        if path.endswith('/status'):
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
    expect(page.locator('#patternMenu')).to_be_hidden()
    page.locator('#recommendMarket').select_option('kospi')
    page.locator('#recommendScan').click()
    page.locator('[data-v6-recommend-target="patternMenu"]').click()
    expect(page.locator('#fullMarketMenu')).to_be_hidden()
    page.locator('#patternMarket').select_option('kosdaq')
    page.locator('#patternScan').click()
    page.locator('#patternCancel').click()
    page.locator('[data-v6-recommend-target="fullMarketMenu"]').click()
    expect(page.locator('#recommendMarket')).to_have_value('kospi')
    expect(page.locator('#recommendCancel')).to_be_enabled()
    page.locator('#recommendCancel').click()
    expect(page.locator('#recommendCancel')).to_be_disabled()
    assert posted == [('run', 'full'), ('run', 'pattern'), ('cancel', 'pattern'), ('cancel', 'full')]
    open_view(page, 'home')
    page.locator('[data-open-results]').click()
    expect(page.locator('#v6FullResults')).to_be_visible()
    expect(page.locator('#v6PatternResults')).to_be_visible()


def research_and_settings(page):
    open_view(page, 'research')
    picker = page.locator('#researchPicker')
    panels = page.locator('#view-research > *').count() - 1
    ids = picker.locator('option').evaluate_all('(nodes) => nodes.map(n => n.value)')
    assert len(ids) == panels + 1 and ids[-1] == 'all', ids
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
        demo = browser.new_page(**mobile)
        demo.on('pageerror', lambda exc: errors.append(str(exc)))
        demo.goto(url, wait_until='domcontentloaded')
        demo_chart(demo, output)
        demo.close()
        page = browser.new_page(**mobile)
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.goto(url, wait_until='domcontentloaded')
        responsive_routes(page)
        independent_searches(page)
        research_and_settings(page)
        assert not errors, errors
        browser.close()
    print(json.dumps({'route_viewports':54,'independent_profiles':2,'report_picker':'all reports',
                      'demo_chart':'passed','uncaught_errors':0}))


if __name__ == '__main__':
    main()
