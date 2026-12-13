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
  let activeScan = 'fullMarketMenu';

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
    const unavailable = Boolean(panel?.hidden);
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
    picker.value = selected ? selected.id : 'all';
    panels.forEach(panel => panel.classList.toggle('workspace-off', Boolean(selected && panel !== selected)));
    syncReportAvailability();
  }

  function setupResearch() {
    const picker = byId('researchPicker');
    const panels = [...byId('view-research').children].slice(1);
    const availability = new MutationObserver(syncReportAvailability);
    panels.forEach(panel => {
      availability.observe(panel, {attributes:true, attributeFilter:['hidden']});
      const title = panel.querySelector('h2, h3, h4, summary');
      const label = title?.textContent.trim() || panel.getAttribute('aria-label');
      if (!panel.id && panel.contains(byId('historyTitle'))) panel.id = 'workspaceHistoricalTests';
      if (panel.id && label) picker.add(new Option(label, panel.id));
    });
    picker.add(new Option('모든 연구 항목 펼치기', 'all'));
    picker.addEventListener('change', () => selectReport(picker.value));
    selectReport(picker.value);
  }

  function syncDataState(view, hasAnalysis) {
    window.NOVAGold?.sync(view, hasAnalysis);
    byId('analysisWelcome').hidden = true;
    document.body.classList.toggle('terminal-no-result', !hasAnalysis);
    byId('backtestWelcome').hidden = view !== 'backtest' || hasAnalysis;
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

  function onViewChange(view, hasAnalysis) {
    document.body.dataset.workspaceView = view;
    closeSymbolEditor();
    syncDataState(view, hasAnalysis);
    all('button[data-view]').forEach(button => {
      if (button.dataset.view === view) button.setAttribute('aria-current', 'page');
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
    const more = byId('v5MoreNav'), menu = byId('v5MoreMenu');
    function closeMore(restoreFocus) {
      if (menu.hidden) return;
      menu.hidden = true;
      more.setAttribute('aria-expanded', 'false');
      if (restoreFocus) more.focus();
    }
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape') {
        if (!menu.hidden) {closeMore(true);return;}
        if (document.body.classList.contains('workspace-editing-symbol')) {closeSymbolEditor();byId('terminalSearch').focus();}
      }
    });
    document.addEventListener('click', e => {
      if (!menu.contains(e.target) && !more.contains(e.target)) closeMore(false);
    });
    more.addEventListener('keydown', e => {
      if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
        e.preventDefault();
        if (menu.hidden) more.click();
        menu.querySelector('button').focus();
      }
    });
  }
  window.NOVAWorkspace = {onViewChange, syncDataState, selectReport, selectScan, focusSymbol, closeSymbolEditor, reportScan,
    flowVisible: () => activeScan === 'popularPanel',
    needsLogin(required) { byId('scanLogin').hidden = !required; }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
