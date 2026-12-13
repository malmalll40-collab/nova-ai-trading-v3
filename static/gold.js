/* Dashboard presentation only. No scanner, trading or research job lifecycle here. */
'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const one = s => document.querySelector(s);
  const desktop = matchMedia('(min-width: 1024px)');
  const chart = $('chartPanel');
  const home = $('goldChart');
  const nav = view => one('[data-view="' + view + '"]').click();
  const root = document.documentElement;
  let generation = 0;
  function theme() {
    const light = root.dataset.theme === 'light';
    const label = light ? '다크 모드' : '라이트 모드';
    $('goldTheme').textContent = light ? '☾' : '☼';
    $('goldTheme').title = label;
    $('goldTheme').setAttribute('aria-label', label);
    one('meta[name="theme-color"]').content = light ? '#F7F6F2' : '#0E0F13';
    one('meta[name="color-scheme"]').content = light ? 'light' : 'dark';
  }
  theme();
  $('goldTheme').onclick = () => {
    root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
    try { localStorage.setItem('nova-display-theme', root.dataset.theme); } catch {}
    theme();
    window.NOVACandles?.render();
  };

  // Move the actual interactive chart, never duplicate it or request another series.
  function placeChart(view) {
    const dock = view === 'home' && desktop.matches;
    if (dock === (chart.parentElement === home)) return;
    if (dock) home.append(chart);
    else $('view-analyze').prepend(chart);
  }
  desktop.addEventListener('change', () => placeChart(document.body.dataset.workspaceView));
  function sync(view, hasAnalysis) {
    placeChart(view);
    if (!hasAnalysis) $('goldLatest').hidden = true;
  }
  function recent({name, symbol, mode, time, price, label, current}) {
    const el = $('goldLatest');
    el.querySelector('strong').textContent = name;
    el.querySelector('b').textContent = price;
    el.querySelector('p').textContent = [symbol, mode, time, '분석 기준가'].join(' · ');
    el.querySelector('div:last-child b').textContent = current ? label : '현재 판단 보류';
    el.querySelector('small').textContent = current ? '완료봉 기준' : '최신성 확인 필요';
    el.hidden = false;
  }
  function jump(id) {
    const el = $(id);
    if (el.tagName === 'DETAILS') el.open = true;
    el.tabIndex = -1;
    el.focus({preventScroll:true});
    el.scrollIntoView({block:'start'});
  }
  function route(key) {
    $('v5MoreMenu').hidden = true;
    $('v5MoreNav').setAttribute('aria-expanded','false');
    if (key === 'signals' || key === 'full') {
      nav('recommendations');
      if (key === 'full') window.NOVAWorkspace.selectScan('fullMarketMenu');
    } else if (key === 'details') {
      if ($('goldLatest').hidden) $('terminalSearch').click();
      else { nav('analyze'); jump('v6SignalLabel'); }
    } else if (key === 'system') {
      nav('home');
      $('homeAaeStatus').open = true;
      jump('novaConnectionPanel');
    } else if (['history','sector','forward'].includes(key)) {
      const id = {history:'aaeDashboardPanel',sector:'sectorProgramPanel',forward:'forwardShadowPanel'}[key];
      nav('research');
      window.NOVAWorkspace.selectReport(id);
      jump(id);
    } else {
      const id = {paper:'paperTitle',cloud:'paperCloudTitle',league:'paperLeagueTitle',evolution:'paperEvolutionTitle'}[key];
      if (id) { if (document.body.dataset.workspaceView !== 'paper') nav('paper'); jump(id); }
    }
  }
  document.querySelectorAll('[data-gold]').forEach(button =>
    button.addEventListener('click', () => route(button.dataset.gold)));
  const status = $('signalSearchStatus');
  new MutationObserver(() => {
    $('goldLast').textContent = status.textContent;
  }).observe(status, {childList:true, subtree:true, characterData:true});
  function filters() {
    const n = $('goldExtra').querySelectorAll('input:checked').length;
    $('goldSelected').textContent = n ? '· ' + n + '개 선택됨' : '';
    $('goldDay').textContent = $('signalSearchDay').value || '최신 완료 거래일';
  }
  $('signalSearchMenu').addEventListener('change', filters);
  $('signalSearchMenu').addEventListener('click', filters);
  filters();

  function clearMarket(msg) {
    $('goldBar').hidden = true;
    $('goldBreadth').replaceChildren();
    $('goldKOSPI').textContent = $('goldKOSDAQ').textContent = '—';
    $('goldStamp').textContent = msg;
  }
  function displayMarket(data) {
    const {day, eligible, previous, counts, indices} = data;
    const stamp = d => d.slice(0,4) + '.' + d.slice(4,6) + '.' + d.slice(6);
    if (![day,eligible].every(d => /^\d{8}$/.test(d)) || day > eligible ||
        !Array.isArray(counts) || counts.length !== 3 ||
        !counts.every(n => Number.isSafeInteger(n) && n >= 0)) throw Error();
    const total = counts.reduce((a,b) => a+b,0);
    if (!total) throw Error();
    const fmt = new Intl.NumberFormat('ko-KR', {minimumFractionDigits:2,maximumFractionDigits:2});
    for (const market of ['KOSPI','KOSDAQ']) {
      const {close, change} = indices[market];
      if (!Number.isFinite(close) || close <= 0) throw Error();
      const el = $('gold' + market);
      el.textContent = fmt.format(close);
      if (Number.isFinite(change) && /^\d{8}$/.test(previous) && previous < day) {
        const diff = document.createElement('small');
        diff.className = change > 0 ? 'rise' : change < 0 ? 'fall' : '';
        diff.textContent = (change > 0 ? '▲ +' : change < 0 ? '▼ −' : '보합 ') + fmt.format(Math.abs(change)) + '%';
        el.append(diff);
      }
    }
    counts.forEach((n,i) => {
      const label = document.createElement('span');
      label.className = ['rise','','fall'][i];
      label.textContent = ['▲ 상승 ','보합 ','▼ 하락 '][i] + n.toLocaleString('ko-KR');
      $('goldBreadth').append(label);
      $('goldBar').children[i].style.width = (100*n/total) + '%';
    });
    $('goldBar').hidden = false;
    $('goldStamp').textContent = 'KRX 저장 종가 ' + stamp(day) +
      (day < eligible ? ' · 지연 / 공개 대상 ' + stamp(eligible) : '') +
      (previous ? ' · 지수는 ' + stamp(previous) + ' 대비' : ' · 지수 전일비 미확인');
  }
  $('goldRefresh').onclick = async () => {
    if (window.NOVA_PREVIEW_DATA || $('goldRefresh').disabled) return;
    const rev = ++generation;
    $('goldRefresh').disabled = true;
    clearMarket('저장된 시장 자료 확인 중…');
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    try {
      const headers = {};
      try {
        const token = sessionStorage.getItem('nova3-token');
        if (token) headers.Authorization = 'Bearer ' + token;
      } catch {}
      const res = await fetch('/api/market/snapshot', {headers,cache:'no-store',signal:controller.signal});
      if (rev !== generation) return;
      if (!res.ok) {
        clearMarket(res.status === 401 ? '로그인 후 조회하세요.' : res.status === 429 ?
          '요청 제한 · 잠시 후 다시 조회하세요.' : '저장 자료 미확인 · 최근 수집 상태를 확인하세요.');
        return;
      }
      const data = await res.json();
      if (rev === generation) displayMarket(data);
    } catch {
      if (rev === generation) clearMarket('시장 자료 미확인 · 다시 조회하세요.');
    } finally {
      clearTimeout(timer);
      $('goldRefresh').disabled = false;
    }
  };
  // One non-blocking archive read per signed-in session on this page.
  // Rechecking the session or changing tabs must not start another query.
  let requested = false;
  new MutationObserver(() => {
    const state = $('authBadge').dataset.state;
    if (!requested && state === 'authenticated' && document.body.dataset.workspaceView === 'home') {
      requested = true;
      $('goldRefresh').click();
    }
    if (['required','unknown'].includes(state)) {
      requested = false;
      generation++;
      clearMarket('조회 전 · KRX 저장 종가 기준');
      $('goldLatest').hidden = true;
    }
  }).observe($('authBadge'), {attributes:true,attributeFilter:['data-state']});
  window.NOVAGold = {sync,recent};
})();
