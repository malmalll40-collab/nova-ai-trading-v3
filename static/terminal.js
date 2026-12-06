/* The chart header describes the displayed candle. Analysis verdicts keep their own clock. */
'use strict';
(() => {
  const byId = id => document.getElementById(id);
  const fields = ['dates', 'open', 'high', 'low', 'close', 'volume', 'partial'];
  const money = new Intl.NumberFormat('ko-KR', {maximumFractionDigits:0});
  let exampleFile;

  function text(id, value) {
    const el = byId(id);
    if (el && el.textContent !== value) el.textContent = value;
  }

  async function example(period) {
    if (!exampleFile) {
      exampleFile = fetch('/static/chart-example.json').then(response => {
        if (!response.ok) throw Error('예시 차트를 불러오지 못했습니다.');
        return response.json();
      }).catch(error => { exampleFile = null; throw error; });
    }
    const rows = (await exampleFile)[period];
    if (!rows?.length) throw Error('이 주기의 예시가 없습니다.');
    const chart = Object.fromEntries(fields.map((field, i) => [field, rows.map(row => row[i])]));
    return {symbol:'DEMO', source:'demo', mode:period.includes('분') ? period : '스윙',
      is_demo:true, publicExample:true, chart_timeframe:period, chart};
  }

  function volumeEvents(chart) {
    const events = [];
    let total = 0;
    chart.volume.forEach((v, i) => {
      if (i >= 10) {
        if (!chart.partial[i] && v > 1.45 * total / 10) events.push(i);
        total -= chart.volume[i - 10];
      }
      total += v;
    });
    return events;
  }

  function periods(active) {
    document.querySelectorAll('[data-terminal-period]').forEach(button =>
      button.setAttribute('aria-pressed', String(button.dataset.terminalPeriod === active)));
  }

  function clear(message, title='차트') {
    text('terminalName', title);
    const star=byId('terminalWatch');if(star)star.hidden=true;
    text('terminalSource', message);
    text('terminalTicker', '');
    text('terminalPrice', '—');
    text('terminalChange', '');
    text('terminalNotice', message);
    for (const id of ['signalPrevious', 'signalNext', 'signalLatest']) {
      if (byId(id)) byId(id).disabled = true;
    }
  }

  function present(data, period, index, archive) {
    const x = data.chart;
    const stamp = String(x.dates[index] || '').replace('T',' ').slice(0,period.includes('분') ? 16 : 10);
    const symbol = data.symbol || '';
    const demo = data.is_demo === true;
    const tf = period === 'analysis' ? (data.mode === '스윙' ? '1d' : data.mode) : period;
    const label = ({'1d':'일봉','1w':'주봉','1mo':'월봉','1y':'연봉'})[tf] || tf;
    const name = demo ? '가상 종목' : window.NOVAConnect?.stockName?.(symbol) || symbol.slice(0,6);
    const exchange = symbol.endsWith('.KQ') ? 'KOSDAQ' : 'KOSPI';
    const unverified = data.display_current_daily?.status==='UNVERIFIED_COMPLETED' && stamp===data.display_current_daily.date && x.display_only?.[index]===true;
    const source = demo ? '예시 데이터' : archive ? '과거 일봉' : unverified ? '미검증 일봉' : x.partial?.[index] ? '미완성 봉' : data.is_stale ? '지연 데이터' : data.source==='kis' ? 'KIS · 종가' : '차트 종가';
    const star=byId('terminalWatch');
    if(star) star.hidden=demo || window.NOVAConnect?.analyzedSymbol?.()!==symbol;
    text('terminalName', name);
    text('terminalSource', source);
    text('terminalTicker', (demo ? 'DEMO' : symbol.slice(0,6)+' · '+exchange)+' · '+stamp+' · '+label+(unverified?' · 차트 전용':''));
    text('terminalPrice', money.format(x.close[index])+'원');
    const prev = x.close[index-1];
    let change = '';
    if (Number.isFinite(prev) && prev > 0) {
      const diff = x.close[index] - prev;
      const sign = diff > 0 ? '+' : diff < 0 ? '−' : '';
      change = sign+money.format(Math.abs(diff))+' ('+sign+(100*Math.abs(diff)/prev).toFixed(2)+'%)';
      byId('terminalChange').dataset.direction = diff > 0 ? 'up' : diff < 0 ? 'down' : 'flat';
    }
    text('terminalChange', change);
    byId('terminalChange').setAttribute('aria-label', change ? '직전 '+label+' 대비 '+change : '직전 봉 자료 없음');
    periods(tf);
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-terminal-period]').forEach(button =>
      button.addEventListener('click', () => window.NOVACandles?.changeTimeframe(button.dataset.terminalPeriod)));
    byId('terminalSearch').addEventListener('click', () => {
      if (document.body.dataset.workspaceView !== 'analyze') document.querySelector('[data-view="analyze"]').click();
      if (document.body.classList.contains('workspace-editing-symbol')) window.NOVAWorkspace?.closeSymbolEditor();
      else window.NOVAWorkspace?.focusSymbol();
    });
    const star = byId('terminalWatch');
    if (star) star.addEventListener('click', () => byId('watchButton').click());
  });
  window.NOVATerminal = {example, volumeEvents, clear, present, periods};
})();
