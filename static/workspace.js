/* Navigation and presentation only. Existing modules own requests, jobs and chart data. */
'use strict';
(() => {
  const byId = id => document.getElementById(id);
  const all = selector => [...document.querySelectorAll(selector)];
  const scanGroups = {
    fullMarketMenu: ['fullMarketMenu', 'v6FullResults'],
    patternMenu: ['patternMenu', 'v6PatternResults'],
    signalSearchMenu: ['signalSearchMenu', 'v6SignalSearchResults'],
    popularPanel: ['popularPanel', 'workspaceFlow']
  };
  let activeScan = 'signalSearchMenu';

  function selectScan(key, {openPopular = true, refreshFlow = true} = {}) {
    if (!Object.hasOwn(scanGroups, key)) return;
    const changedFlow = (activeScan === 'popularPanel') !== (key === 'popularPanel');
    activeScan = key;
    document.body.dataset.scan = key;
    byId('recommendTitle').textContent = key === 'signalSearchMenu' ? '매수신호 찾기' : '종목 추천';
    const visible = scanGroups[key];
    Object.values(scanGroups).flat().forEach(id => {
      byId(id)?.classList.toggle('workspace-off', !visible.includes(id));
    });
    document.querySelector('.v6-search-controls').classList.toggle('workspace-off',
      key !== 'fullMarketMenu' && key !== 'patternMenu' && key !== 'signalSearchMenu');
    all('[data-v6-recommend-target]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.v6RecommendTarget === key));
    });
    const popular = byId('popularPanel');
    popular.open = key === 'popularPanel' && openPopular;
    if (changedFlow && refreshFlow && window.NOVAConnect?.currentView() === 'recommendations') {
      window.NOVAFlow?.onViewChange('recommendations');
    }
  }

  function syncReportAvailability() {
    const picker = byId('researchPicker');
    const panel = byId(picker.value);
    const unavailable = !byId('reportTools').hidden && Boolean(panel?.hidden);
    byId('researchUnavailable').hidden = !unavailable;
    if (unavailable) {
      const label = picker.selectedOptions[0].textContent;
      byId('researchUnavailableText').textContent = label + '에 표시할 자료가 없습니다. 종목을 분석한 뒤 다시 확인하세요.';
    }
  }

  function selectReport(id) {
    const picker = byId('researchPicker');
    const panels = [...byId('view-research').children].slice(1);
    const target = byId(id);
    const selected = panels.find(panel => panel === target || panel.contains(target));
    if (id !== 'all' && !selected) return;
    displayReports('detail');
    picker.value = selected ? selected.id : 'all';
    panels.forEach(panel => panel.classList.toggle('workspace-off', Boolean(selected && panel !== selected)));
    syncReportAvailability();
  }

  // The picker remains the source of truth, including panels added in future releases.
  const topics = {
    sector:['시장·업종 연구', 'regimeAdaptivePanel','sectorProgramPanel','higherTrendPanel','v5LivePanel'],
    history:['종목·과거 검증','entryTimingPanel','signalRankingPanel','candleResearchPanel','signalPerformancePanel','workspaceHistoricalTests'],
    forward:['미래 관측','unified560Panel','evidencePanel'],
    paper:['모의투자','forwardShadowPanel'],
    system:['데이터·시스템 상태','opsDiagnosticsPanel'],
    strategy:['신호·전략 연구']
  };
  let reportTopic = '';
  function displayReports(mode) {
    byId('researchDirectory').hidden = mode !== 'index';
    byId('reportMatches').hidden = mode !== 'list';
    byId('reportTools').hidden = mode !== 'detail';
    const shortcuts = document.querySelector('.research-shortcuts');
    shortcuts.hidden = mode !== 'index';
    shortcuts.open = false;
    if (mode !== 'detail') {
      [...byId('view-research').children].slice(1).forEach(p => p.classList.add('workspace-off'));
      byId('researchUnavailable').hidden = true;
    }
    if (document.body.dataset.workspaceView === 'research') {
      const back = byId('navReturn');
      back.hidden = mode === 'index';
      back.textContent = mode === 'detail' && byId('reportMatches').childElementCount ? '← 연구 목록' : '← 연구센터';
    }
  }

  function browseReports(topic = '') {
    reportTopic = topic;
    const search = byId('reportSearch');
    if (topic) search.value = '';
    const query = search.value.trim().toLowerCase().replace(/\s/g,'');
    const list = byId('reportMatches');
    list.replaceChildren();
    displayReports('list');
    const options = [...byId('researchPicker').options].filter(o => o.value !== 'all');
    for (const key of ['strategy','history','sector','forward','paper','system']) {
      if (topic && key !== topic) continue;
      const heading = document.createElement('h3');
      heading.textContent = topics[key][0];
      const rows = document.createElement('div');
      rows.className = 'nav-list';
      for (const option of options) {
        const category = Object.keys(topics).find(t => topics[t].includes(option.value)) || 'strategy';
        const label = option.value === 'atrResearchPanel' ? 'ATR · '+option.text : option.text;
        if (key !== category || !(heading.textContent+label).toLowerCase().replace(/\s/g,'').includes(query)) continue;
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = label;
        button.onclick = () => {
          selectReport(option.value);
          byId('researchPicker').focus({preventScroll:true});
          window.scrollTo(0,0);
        };
        rows.append(button);
      }
      if (rows.childElementCount) list.append(heading, rows);
    }
    if (query && !topic) {
      const destinations = [
        ['AI 자기진화', () => byId('researchDirectory').querySelector('[data-gold="evolution"]').click()],
        ['자동 연구 · 미래 검증 저장 현황', () => {
          search.value='';displayReports('index');
          byId('receiptDetails').open=true;byId('receiptRefresh').focus();
        }]
      ];
      for (const [label,open] of destinations) {
        if (!label.toLowerCase().replace(/\s/g,'').includes(query)) continue;
        const button = document.createElement('button');
        button.type='button';button.className='secondary-button';button.textContent=label;
        button.onclick=open;list.append(button);
      }
    }
    if (!list.childElementCount) list.textContent = '일치하는 연구 항목이 없습니다.';
    if (topic) window.scrollTo(0,0);
  }

  function setupResearch() {
    const picker = byId('researchPicker');
    const panels = [...byId('view-research').children].slice(1);
    const availability = new MutationObserver(syncReportAvailability);
    panels.forEach(panel => {
      availability.observe(panel, {attributes:true, attributeFilter:['hidden']});
      const title = panel.querySelector('h2, h3, h4, summary');
      const label = panel.id === 'v5LivePanel' ? panel.getAttribute('aria-label') : title?.textContent.trim() || panel.getAttribute('aria-label');
      if (!panel.id && panel.contains(byId('historyTitle'))) panel.id = 'workspaceHistoricalTests';
      if (panel.id && label) picker.add(new Option(label, panel.id));
    });
    picker.add(new Option('모든 연구 항목 펼치기', 'all'));
    picker.addEventListener('change', () => selectReport(picker.value));
    const search = byId('reportSearch');
    search.placeholder = '연구 항목 찾기 · 전체 '+panels.length+'개';
    search.addEventListener('focus', () => browseReports());
    search.addEventListener('click', () => { if (byId('reportMatches').hidden) browseReports(); });
    search.addEventListener('input', () => browseReports());
    displayReports('index');
  }

  function syncDataState(view, hasAnalysis) {
    const symbol = byId('symbolInput').value.trim().toUpperCase();
    const analyzed = window.NOVAConnect?.analyzedSymbol?.();
    const changed = Boolean((analyzed || document.body.dataset.lookupSymbol) && /^\d{6}\.(KS|KQ)$/.test(symbol) && analyzed !== symbol);
    if (hasAnalysis && analyzed === symbol) delete document.body.dataset.lookupSymbol;
    const stock = ['analyze','finance','news'].includes(view);
    byId('stockTabs').hidden = !stock;
    byId('stockLinks').hidden = !stock;
    byId('historyLinks').hidden = view !== 'backtest';
    byId('stockPrompt').hidden = view !== 'analyze' || (!changed && (hasAnalysis || document.body.dataset.stock !== 'analysis'));
    byId('stockLoad').textContent = /^\d{6}\.(KS|KQ)$/.test(symbol) ? '선택 종목 분석' : '종목 찾아 분석';
    document.body.classList.toggle('stock-changed', changed);
    window.NOVAGold?.sync(view, hasAnalysis && !changed);
    byId('analysisWelcome').hidden = true;
    document.body.classList.toggle('terminal-no-result', !hasAnalysis);
    byId('backtestWelcome').hidden = view !== 'backtest' || (hasAnalysis && !changed);
    all('[data-current-symbol]').forEach(label => {
      const code = byId('symbolInput').value.trim();
      const stock = window.NOVAConnect?.selected?.();
      label.textContent = stock?.symbol === code && stock.name ? stock.name + ' · ' + code : code || '선택 전';
    });
  }

  function closeSymbolEditor() {
    document.body.classList.remove('workspace-editing-symbol');
    byId('terminalSearch').setAttribute('aria-expanded','false');
    all('[data-edit-symbol]').forEach(button => button.setAttribute('aria-expanded', 'false'));
  }

  function focusSymbol() {
    document.body.classList.add('workspace-editing-symbol');
    byId('terminalSearch').setAttribute('aria-expanded','true');
    const field = byId('symbolInput');
    field.focus({preventScroll:true});
    field.select();
  }

  const parentTab = {
    news:'analyze', finance:'analyze', backtest:'research', forward:'research',
    evolution:'research', watchlist:'more', guide:'more', paper:'more', system:'more'
  };
  let previousView = 'home';
  function stockSection(key) {
    document.body.dataset.stock = key;
    all('#stockTabs button:not([data-edit-symbol])').forEach(button => {
      button.setAttribute('aria-pressed', String((button.dataset.stock || button.dataset.view) === key));
    });
    if (key === 'analysis' || key === 'chart') {
      const empty = document.body.classList.contains('terminal-no-result');
      byId('stockPrompt').hidden = !document.body.classList.contains('stock-changed') && (key !== 'analysis' || !empty);
    }
  }

  function onViewChange(view, hasAnalysis) {
    const before = document.body.dataset.workspaceView;
    if (['finance','news'].includes(view) && view === before) {
      document.body.dataset.lookupSymbol = byId('symbolInput').value.trim();
    }
    if (view === 'more' && before && before !== 'more') previousView = before;
    const tab = parentTab[view] || view;
    const more = view === 'more';
    byId('v5MoreMenu').hidden = !more;
    byId('v5MoreNav').setAttribute('aria-expanded', String(more));
    const back = byId('navReturn');
    back.hidden = !parentTab[view] || tab === 'analyze';
    back.textContent = tab === 'research' ? '← 연구센터' : '← 더보기';
    const status = document.querySelector('.v6-home-status');
    if (view === 'system') {
      byId('view-system').append(status);
      byId('homeAaeStatus').open = true;
    }
    else if (status.parentElement === byId('view-system')) byId('view-home').append(status);
    stockSection(view === 'analyze' ? 'chart' : view);
    document.body.dataset.workspaceView = view;
    closeSymbolEditor();
    syncDataState(view, hasAnalysis);
    if (view === 'research') {
      byId('reportMatches').replaceChildren();
      reportTopic = '';
      byId('reportSearch').value = '';
      displayReports('index');
    }
    all('button[data-view]').forEach(button => {
      const current = button.dataset.view === (button.closest('.terminal-nav') ? tab : view);
      button.classList.toggle('active', current);
      if (current) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    if (view === 'home') {
      const today = new Intl.DateTimeFormat('ko-KR', {
        month:'numeric', day:'numeric', timeZone:'Asia/Seoul'
      }).format(new Date());
      byId('homeToday').textContent = today + ' · 한국시간';
    }
  }

  function reportScan(profile, state) {
    const note = document.querySelector('[data-result-note="' + (profile === 'full' ? 'recommend' : 'pattern') + '"]');
    if (!note) return;
    const messages = {
      idle:'검색을 실행하면 이곳에 결과가 표시됩니다.', queued:'검색이 대기 중입니다.',
      running:'검색 중입니다. 완료되면 결과를 표시합니다.', finalizing:'결과를 정리하고 있습니다.',
      cancelling:'취소 요청을 처리하고 있습니다.', cancelled:'검색을 취소했습니다.',
      failed:'검색에 실패했습니다. 검색 화면에서 원인을 확인하세요.',
      complete:'현재 선택 조건에 표시할 결과가 없습니다. 검색 화면에서 완료 상태와 조건을 확인하세요.'
    };
    note.textContent = state?.result?.freshness_hold ? '최신 자료 대기 · 이전 기준일 참고 결과 확인' : (messages[state?.status] || '검색 상태를 확인할 수 없습니다.');
  }

  function init() {
    selectScan(activeScan);
    setupResearch();
    all('[data-v6-recommend-target]').forEach(button => {
      button.addEventListener('click', () => selectScan(button.dataset.v6RecommendTarget));
    });
    all('[data-edit-symbol]').forEach(button => button.addEventListener('click', () => {
      const opening = !document.body.classList.contains('workspace-editing-symbol');
      closeSymbolEditor();
      if (opening) {
        document.body.classList.add('workspace-editing-symbol');
        button.setAttribute('aria-expanded', 'true');
        focusSymbol();
        byId('workspaceQuery').scrollIntoView({block:'start'});
      }
    }));
    byId('showHistoricalDate').addEventListener('click', () => {
      const date=byId('terminalDate');date.hidden=!date.hidden;
      byId('showHistoricalDate').setAttribute('aria-expanded',String(!date.hidden));
      if(date.hidden)return;
      byId('historicalDateTitle').focus({preventScroll:true});
      byId('historicalDateTitle').scrollIntoView({block:'start'});
    });
    all('#stockTabs [data-stock]').forEach(button => button.addEventListener('click', () => {
      if (document.body.dataset.workspaceView !== 'analyze') window.NOVAConnect.selectView('analyze');
      stockSection(button.dataset.stock);
      if (button.dataset.stock === 'chart') requestAnimationFrame(() => window.NOVACandles?.render());
      window.scrollTo(0,0);
    }));
    byId('navReturn').onclick = () => {
      const view = document.body.dataset.workspaceView;
      if (view === 'research') {
        const search = byId('reportSearch');
        if (!byId('reportTools').hidden && (reportTopic || search.value || byId('reportMatches').childElementCount)) {
          browseReports(reportTopic);
        } else {
          search.value = '';
          displayReports('index');
        }
        window.scrollTo(0,0);
      } else window.NOVAConnect.selectView(parentTab[view] || 'home');
    };
    const more = byId('v5MoreNav');
    document.addEventListener('keydown', e => {
      if (e.key !== 'Escape' || document.querySelector('dialog[open]')) return;
      if (document.body.classList.contains('workspace-editing-symbol')) {
        closeSymbolEditor();byId('terminalSearch').focus();
      } else if (document.body.dataset.workspaceView === 'more') {
        window.NOVAConnect.selectView(previousView);
        more.focus();
      }
    });
    more.addEventListener('keydown', e => {
      if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
        e.preventDefault();
        if (byId('v5MoreMenu').hidden) more.click();
        byId('v5MoreMenu').querySelector('button').focus();
      }
    });
  }
  window.NOVAWorkspace = {onViewChange, syncDataState, selectReport, selectScan, browseReports, stockSection, focusSymbol, closeSymbolEditor, reportScan,
    flowVisible: () => activeScan === 'popularPanel',
    needsLogin(required) { byId('scanLogin').hidden = !required; }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
