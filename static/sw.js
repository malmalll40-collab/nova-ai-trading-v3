/* Keep an offline shell, but fetch frequently changing JS/CSS from network first. Never cache API/market responses. */
const CACHE_NAME='nova3-shell-v45-korea-only-chartfirst-popular-breadth-status-rank-20261120-kis-four-period-rest-four-analysis-modes-kis-default-v2-evidence451-kis-intraday-context-20261123-session-aware-auto-analysis-20261123-evidence460-merged-regime470-regime471-click-ready-stock-identity472-core-compare473-candle-research474-v5-lab-ui-v534-regular-session-reconstruction-20261124-r2-v543-session-research-v544-chart-display-v550-research-v551-chart-probe-v552-analysis-regime-v561-hierarchical-v570-causal-risk-research-v585-pattern-ui-app-__NOVA_APP_VERSION__-krx-date-probe-20261127-forward-dashboard-v14-atr-overlay-v3-energy-pro-date-jump-replay3-mobile-workspace-2-chart-terminal-2-usability-freshness-guard-reference-reconnect-onboard-v4-token-settings-serial-restore-scan-reconnect-v3-manual-only-chart-fast-v1-tv-preview-v2-signal-search-date6-pps-research-v1-pps-search3-pps-chart4-etf2-aae2-dateclarity1-hybrid2-latest3-ux1-ux2-chartfix1-minute2-rate1-sector1-flowlink1-flowgraph1-strength2-kiwoomws2-paper1-cloud1-league3-evolution3-gold1-nav2-receipts1-date1-coverage1-period1';
const FILES=['/static/research_receipts.js','/static/gold.js','/static/gold.css','/static/theme.js','/static/paper_evolution_ui.js','/static/paper_league_ui.js','/static/paper_cloud.js','/static/paper_ledger.js','/static/paper_account.js','/static/paper_account.css','/static/tradingview-adapter.js','/static/tradingview-preview.js','/static/onboarding.css','/static/onboarding.js','/static/terminal.css','/static/terminal.js','/static/chart-example.json','/static/icons/nova-chart-mark.png','/static/workspace.css','/static/workspace.js','/static/energy_research.js','/static/pps_research.js','/static/atr_research.js','/static/forward_shadow.js','/','/static/styles.css','/static/app.js','/static/candles.js','/static/ops_diagnostics.js','/static/news.js','/static/pattern_research.js','/static/recommendations.js','/static/hybrid_preview.js','/static/signal_search.js','/static/aae_etf_info.js','/static/aae_dashboard.js','/static/sector_program.js','/static/popular.js','/static/recommendation_history.js','/static/investor_flow.js','/static/intraday_context.js','/static/journal.js','/static/v5_dashboard.js','/static/monitor.js','/manifest.webmanifest','/static/icons/icon-192.png','/static/icons/icon-512.png'];
const RELEASE='__NOVA_APP_VERSION__';
const RELEASED_JS=['/static/research_receipts.js','/static/gold.js','/static/gold.css','/static/theme.js','/static/paper_evolution_ui.js','/static/paper_league_ui.js','/static/paper_cloud.js','/static/paper_ledger.js','/static/paper_account.js','/static/paper_account.css','/static/investor_flow.js','/static/tradingview-adapter.js','/static/tradingview-preview.js','/static/onboarding.css','/static/onboarding.js','/static/terminal.css','/static/terminal.js','/static/workspace.css','/static/workspace.js','/static/energy_research.js','/static/pps_research.js','/static/atr_research.js','/static/forward_shadow.js','/static/pattern_research.js','/static/recommendations.js','/static/hybrid_preview.js','/static/signal_search.js','/static/aae_etf_info.js','/static/aae_dashboard.js','/static/sector_program.js','/static/candles.js','/static/styles.css','/static/app.js','/static/v5_dashboard.js'];
const INSTALL_FILES=FILES.map(path=>RELEASED_JS.includes(path)?path+'?v='+RELEASE+(path==='/static/sector_program.js'?'-sector1':path==='/static/aae_dashboard.js'?'-aae2-ux2':path==='/static/aae_etf_info.js'?'-etf2':path==='/static/signal_search.js'?'-pps3-dateclarity1-latest3-ux1':path==='/static/recommendations.js'?'-dateclarity1-ux1':path==='/static/hybrid_preview.js'?'-hybrid2':path==='/static/investor_flow.js'?'-flowlink1-flowgraph1-strength2':path==='/static/candles.js'?'-ppschart4-chartfix1-minute2-rate1-flowlink1-flowgraph1-strength2-kiwoomws2':path==='/static/terminal.js'?'-chartfix1':path==='/static/terminal.css'?'-date6-ux1':path==='/static/app.js'?'-date6-paper1':''):path);
self.addEventListener('install',e=>{e.waitUntil(caches.open(CACHE_NAME).then(c=>c.addAll(INSTALL_FILES.map(path=>new Request(path,{cache:'reload'})))).then(()=>self.skipWaiting()));});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k!==CACHE_NAME).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));});
self.addEventListener('fetch',e=>{
 if(e.request.method!=='GET')return;
 const url=new URL(e.request.url);
 if(url.origin!==self.location.origin)return;
 if(url.pathname.startsWith('/api/')||url.pathname==='/healthz')return; // network-only, no stale trading data
 if(e.request.mode==='navigate'){
   e.respondWith(fetch(e.request,{cache:'no-store'}).catch(async()=>{const cache=await caches.open(CACHE_NAME);return (await cache.match('/'))||Response.error();}));return;
 }
 if(FILES.includes(url.pathname)){
   // JS and CSS are updated frequently; network-first prevents an installed PWA
   // from serving stale market-scan UI after a code release. Keep offline fallback.
   if(url.pathname.endsWith('.js')||url.pathname.endsWith('.css')){
     e.respondWith((async()=>{
       try{
         const response=await fetch(e.request,{cache:'no-store'});
         if(response.ok){
           try{const cache=await caches.open(CACHE_NAME);await cache.put(e.request,response.clone());}catch{}
         }
         return response;
       }catch{const cache=await caches.open(CACHE_NAME);return (await cache.match(e.request))||Response.error();}
     })());
   }else{
     e.respondWith(caches.match(e.request).then(x=>x||fetch(e.request)));
   }
 }
});
