/* NOVA v4.1 — Self-contained OHLC canvas, exchange-calendar W/M/Y bars.
 * Chart timeframe is READ-ONLY and is independent of the trading signal mode.
 * Public API data are never written to browser storage; only the user's
 * timeframe selection is remembered. No CDN or remote JS dependencies.
 */
'use strict';
(()=>{
 let base=null,current=null,mode='candles',visible=65,offset=0,hovered=null;
 let exampleEvents=[],exampleMarker=null,restorePeriod=null;
 let dragging=null,pinch=null,bound=false,request=null,serial=0;
 const archivePointers=new Map();let archiveGesture=null;
 const signalChart=()=>Boolean(historical?.signalNotice);
 function resetArchiveGesture(){archivePointers.clear();archiveGesture=null;}
 let historical=null,datePending=false,latestDaily=null,savedIdentity=null;
 let liveTimer=null,liveController=null,livePending=false;
 let kiwoomSocket=null,kiwoomView=null,kiwoomFreshAt=0,kiwoomTimer=null;
 let kiwoomAttempt='',kiwoomStatusRequest=null,kiwoomLastConnect=0;
 function kiwoomStop(message){
   if(kiwoomStatusRequest){kiwoomStatusRequest.abort();kiwoomStatusRequest=null;}
   const ws=kiwoomSocket;kiwoomSocket=null;
   if(ws){ws.onclose=null;ws.onerror=null;ws.onmessage=null;ws.close();}
   if(kiwoomTimer!==null){clearTimeout(kiwoomTimer);kiwoomTimer=null;}
   const had=!!kiwoomView;kiwoomView=null;kiwoomFreshAt=0;
   if(byId('kiwoomChartState'))byId('kiwoomChartState').textContent=message||'미연결 · KIS REST 유지';
   if(had)requestAnimationFrame(render);
 }
 function kiwoomContext(){return !historical&&!datePending&&!document.hidden&&!window.NOVA_PREVIEW_DATA&&timeframe==='1d'&&provider==='kis'&&base?.is_demo===false&&current?.symbol===base?.symbol&&/^\d{6}\.K[SQ]$/.test(base.symbol)&&window.NOVAConnect?.currentView()==='analyze';}
 function kiwoomDisplay(event){
   if(!kiwoomContext()||event?.type!=='daily_partial'||event.symbol!==base.symbol||event.source!=='KIWOOM_0B_KRX'||event.partial!==true||event.display_only!==true||event.signal_authorized!==false||event.orders_enabled!==false)return null;
   const now=Date.now(),today=new Date(now+9*3600000).toISOString().slice(0,10),trade=Date.parse(event.trade_time),obs=Date.parse(event.observed_at);
   if(event.day!==today||!Number.isFinite(trade)||!Number.isFinite(obs)||trade>obs||obs>now+2000||now-trade>8000)return null;
   const b=event.bar;if(!b||!['open','high','low','close','volume'].every(k=>Number.isSafeInteger(b[k])&&b[k]>0)||b.low>Math.min(b.open,b.close)||b.high<Math.max(b.open,b.close))return null;
   const x=current.chart,last=x.dates.length-1,day=chartDate(x.dates[last]);
   if(day>today||(day===today&&!x.partial?.[last]))return null;
   // Never merge KIS and Kiwoom OHLCV. Build a private display copy.
   const chart=Object.fromEntries(Object.entries(x).map(([k,v])=>[k,Array.isArray(v)?v.slice():v]));
   if(!Array.isArray(chart.partial))chart.partial=chart.dates.map(()=>false);
   if(!Array.isArray(chart.display_only))chart.display_only=chart.dates.map(()=>false);
   const i=day===today?last:last+1;
   if(i>last){for(const [k,v] of Object.entries(chart))if(Array.isArray(v)&&v.length===last+1)v.push(null);chart.dates[i]=today;}
   for(const k of ['open','high','low','close','volume'])chart[k][i]=b[k];
   chart.partial[i]=true;chart.display_only[i]=true;updateEmaOnCurrent(chart,i);
   return {...current,chart,kiwoom_display_only:true};
 }
 async function autoKiwoom(id,session){
   if(!kiwoomContext()||serial!==id||session?.calendar_verified!==true||session?.is_open!==true||kiwoomSocket||kiwoomStatusRequest)return;
   const symbol=base.symbol,day=String(session.day||session.as_of||'').slice(0,10);
   if(!/^\d{4}-\d{2}-\d{2}$/.test(day))return;
   const key=id+'/'+symbol+'/'+day;
   if(kiwoomAttempt===key|| (kiwoomLastConnect&&Date.now()-kiwoomLastConnect<60000))return;
   kiwoomAttempt=key;
   const ctrl=new AbortController();kiwoomStatusRequest=ctrl;
   const timeout=setTimeout(()=>ctrl.abort(),5000);
   try{
     const r=await fetch('/api/realtime/kiwoom/chart-status',{headers:getAuth(),credentials:'same-origin',cache:'no-store',signal:ctrl.signal});
     if(!r.ok)throw Error('상태 조회 실패');
     const q=await r.json();
     if(ctrl.signal.aborted||kiwoomStatusRequest!==ctrl||serial!==id||base?.symbol!==symbol||!kiwoomContext())return;
     if(q.enabled!==true){kiwoomStop('실시간 연결 미활성 또는 정규장 종료 · KIS 유지');return;}
     const url=new URL('/api/realtime/kiwoom/chart-stream',location.href);url.protocol=location.protocol==='https:'?'wss:':'ws:';url.searchParams.set('symbol',symbol);
     kiwoomLastConnect=Date.now();
     const ws=new WebSocket(url);kiwoomSocket=ws;
     byId('kiwoomChartState').textContent='연결 요청 · 실제 체결 미확인';
     const check=()=>{if(kiwoomSocket!==ws)return;if(!kiwoomContext()||serial!==id){kiwoomStop();return;}
       if(kiwoomView&&Date.now()-kiwoomFreshAt>8000){kiwoomView=null;requestAnimationFrame(render);byId('kiwoomChartState').textContent='체결 지연 · KIS 봉 복귀';}
       kiwoomTimer=setTimeout(check,1000);};kiwoomTimer=setTimeout(check,1000);
     ws.onmessage=e=>{if(kiwoomSocket!==ws||serial!==id||!kiwoomContext()){kiwoomStop();return;}
       try{const event=JSON.parse(e.data);
         if(event.type==='registered'){byId('kiwoomChartState').textContent='구독 승인 · 체결 대기';return;}
         if(event.type==='complete'||event.type==='unavailable'){kiwoomStop('실시간 관찰 종료 · KIS REST 유지');return;}
         const view=kiwoomDisplay(event);if(!view)return;
         if(kiwoomView&&view.chart.volume.at(-1)<=kiwoomView.chart.volume.at(-1))return;
         kiwoomView=view;kiwoomFreshAt=Date.now();
         byId('kiwoomChartState').textContent='키움 KRX 체결 '+event.trade_time.slice(11,19)+' · 현재 미완성 일봉 · 분석 미반영';
         requestAnimationFrame(render);
       }catch{kiwoomStop('체결 응답 검증 실패 · KIS 유지');}};
     ws.onclose=ws.onerror=()=>{if(kiwoomSocket===ws)kiwoomStop('키움 연결 종료 · KIS REST 유지');};
   }catch{if(kiwoomStatusRequest===ctrl&&serial===id&&base?.symbol===symbol)kiwoomStop('키움 연결 실패 · KIS REST 유지');}
   finally{clearTimeout(timeout);if(kiwoomStatusRequest===ctrl)kiwoomStatusRequest=null;}
 }
 let researchLookup=new Map();
 let lastSessionPhase=null,analysisPhase=null;
 // KIS is the default *display* source. The independent analysis
 // provider (and therefore trading signal computation) remains unchanged.
 let provider='kis';
 const recent=new Map();
 const byId=id=>document.getElementById(id);
 const clamp=(x,min,max)=>Math.max(min,Math.min(max,x));
 const fmt=n=>Number(n).toLocaleString('ko-KR',{maximumFractionDigits:Math.abs(n)<100?2:0});
 const timeframeLabel={'5분':'5분봉','15분':'15분봉','analysis':'분석 주기','1d':'일봉','1w':'주봉','1mo':'월봉','1y':'연봉'};
 const periods=new Set(Object.keys(timeframeLabel));
 let timeframe='1d';
 let awaitingAnalysis=false;
 // One-time migration: an existing default of 'analysis' or '기존 공급원'
 // should not prevent KIS from appearing automatically on first launch.
 // After migration, honour any manual choices across subsequent visits.
 try {
   const providerKey='nova4-chart-provider', periodKey='nova4-chart-timeframe';
   const migrationKey='nova45-kis-chart-default-v1';
   const oldProvider=localStorage.getItem(providerKey);
   const oldPeriod=localStorage.getItem(periodKey);
   if(localStorage.getItem(migrationKey)==='1'){
     if(oldProvider==='analysis'||oldProvider==='kis')provider=oldProvider;
     if(periods.has(oldPeriod))timeframe=oldPeriod;
   }else{
     if(periods.has(oldPeriod)&&oldPeriod!=='analysis')timeframe=oldPeriod;
     localStorage.setItem(providerKey,'kis');
     localStorage.setItem(periodKey,timeframe);
     localStorage.setItem(migrationKey,'1');
   }
 }catch{}
 function valid(data){
   if(!data?.chart)return false;
   const x=data.chart,n=x.dates?.length||0;
   return n>=2 && ['open','high','low','close','volume'].every(k=>Array.isArray(x[k])&&x[k].length===n)
       && x.close.every((v,i)=>Number.isFinite(v)&&v>0&&Number.isFinite(x.open[i])&&Number.isFinite(x.high[i])&&Number.isFinite(x.low[i])
                    && Number.isFinite(x.volume[i])&&x.volume[i]>=0&&x.low[i]<=Math.min(v,x.open[i])&&x.high[i]>=Math.max(v,x.open[i]));
 }
 // First-paint preview from the already downloaded swing analysis only.
 // Never label it as the authoritative long-history response or allow markers.
 function initialDailyPreview(data,source,period){
   if(source!=='kis'||period!=='1d'||data?.source!=='kis'||data.mode!=='스윙'||data.is_demo!==false||data.asof_evaluation_only||!valid(data))return null;
   const x=data.chart;
   if(!x.dates.every((d,i)=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}(?:T00:00:00(?:\.0+)?(?:Z|[+-]\d{2}:\d{2})?)?$/.test(d)&&(i===0||d>x.dates[i-1])))return null;
   const chart=Object.fromEntries(Object.entries(x).map(([k,v])=>[k,Array.isArray(v)?v.slice():v]));
   chart.display_only=chart.dates.map(()=>true);
   return chart;
 }
 function chartDates(period,data,analysis){
   const day=String(data.last_completed_daily||'').slice(0,10)||'미확인';
   if(period!=='1d')return '기간 자료 날짜 '+day;
   const label='가격차트 기준 완료봉 '+day;
   if(analysis?.mode!=='스윙'||analysis.is_demo)return label;
   const source=analysis.completed_session?.latest_completed_session;
   if(!/^\d{4}-\d{2}-\d{2}$/.test(source||''))return label+' · 신호 분석일 미확인';
   const detail=analysis.daily_integrity?.session_reconstructed?' (정규장 재구성)':'';
   return label+' · 신호 분석일 '+source+detail;
 }
 function setStatus(str,type=''){
   const el=byId('candleStatus');if(!el)return;
   el.textContent=str;el.className='candle-status '+type;
 }
 function liveStatus(message,variant=''){
   const el=byId('candleLiveStatus');if(!el)return;
   el.textContent=message;
   el.className='candle-live-status '+variant;
 }
 function stopLive(){
   kiwoomStop();kiwoomAttempt='';
   if(liveTimer!==null){clearTimeout(liveTimer);liveTimer=null;}
   if(liveController){liveController.abort();liveController=null;}
   livePending=false;
 }
 const getAuth=()=>{const headers={};try{const token=sessionStorage.getItem('nova3-token')||'';if(token)headers.Authorization='Bearer '+token;}catch{}return headers;};
 // Server-side KRX calendar prevents holiday/exam-day false live polling.
 // Unknown means unknown, not a presumed trading day.
 let sessionCache=null,sessionAt=0;
 async function marketSession(){
   if(sessionCache && Date.now()-sessionAt<45_000)return sessionCache;
   try{
     const response=await fetch('/api/market/session', {headers:getAuth(),credentials:'same-origin',cache:'no-store'});
     if(!response.ok)throw new Error(`HTTP ${response.status}`);
     const data=await response.json();
     sessionCache=data;sessionAt=Date.now();return data;
   }catch{
     return {status:'UNKNOWN',is_open:false,reason:'거래소 운영일 확인 실패 · 자동 갱신 보류'};
   }
 }
 function updateEmaOnCurrent(x,i){
   for(const [key,span] of [['ema20',20],['ema50',50]]){
     if(!Array.isArray(x[key]))continue;
     const prior=i>0?x[key][i-1]:null;
     x[key][i]=prior!=null&&Number.isFinite(prior)?x.close[i]*(2/(span+1))+prior*(1-2/(span+1)):null;
   }
 }
 function applySnapshot(res){
   if(!res?.available||!res.bar||!current||!valid(current))return false;
   const x=current.chart, i=x.dates.length-1, day=String(res.date||'');
   if(!/^\d{4}-\d{2}-\d{2}$/.test(day)||day<x.dates[i])return false;
   const b=res.bar;
   if(!['open','high','low','close','volume'].every(k=>Number.isFinite(b[k]))||b.open<=0||b.close<=0||b.volume<=0||b.low<=0||b.high<Math.max(b.open,b.close)||b.low>Math.min(b.open,b.close))return false;
   if(day===x.dates[i]&&timeframe==='1d'&&!x.partial?.[i])return false; // Never overwrite a completed regular daily candle with a quote snapshot.
   if(day===x.dates[i]&&x.partial?.[i]&&Number(x.volume[i])>b.volume)return false;
   if(day>x.dates[i]){
     x.dates.push(day);
     for(const k of ['open','high','low','close','volume'])x[k].push(b[k]);
     if(!Array.isArray(x.partial))x.partial=Array(x.dates.length-1).fill(false);
     x.partial.push(true);
     for(const k of ['ema20','ema50'])if(Array.isArray(x[k]))x[k].push(null);
     if(x.dates.length>240){for(const k of ['dates','open','high','low','close','volume','partial','ema20','ema50'])if(Array.isArray(x[k]))x[k].shift();}
   }else{
     for(const k of ['open','high','low','close','volume'])x[k][i]=b[k];
     if(!Array.isArray(x.partial))x.partial=Array(x.dates.length).fill(false);
     x.partial[i]=true;
   }
   updateEmaOnCurrent(x,x.dates.length-1);
   if(byId('chartEnd'))byId('chartEnd').textContent=`${timeframeLabel[timeframe]} · ${periodStamp(x.dates[x.dates.length-1])}`;
   // Do not reset zoom, drag position or the user's currently hovered candle.
   if(valid(current))requestAnimationFrame(render);
   return true;
 }
 function scheduleLive(id,ms=20000){
   if(historical||datePending||serial!==id||!base||document.hidden||window.NOVA_PREVIEW_DATA)return;
   if(liveTimer!==null)clearTimeout(liveTimer);
   liveTimer=setTimeout(()=>{liveTimer=null;void pollLive(id);},ms);
 }
 function analysisKey(stamp){const t=String(stamp||'').replace(' ','T');return base?.mode==='스윙'?t.slice(0,10):t.slice(0,16);}
 function applyAnalysisRows(res){
   if(!current||!valid(current)||!base||res?.symbol!==base.symbol||res?.mode!==base.mode||!Array.isArray(res.rows))return false;
   const x=current.chart,cut=analysisKey(base.chart.dates.at(-1)),day=String(res.retrieved_at||'').slice(0,10);
   if(!/^\d{4}-\d{2}-\d{2}$/.test(day))return false;
   let changed=false;
   if(!Array.isArray(x.partial))x.partial=Array(x.dates.length).fill(false);
   if(!Array.isArray(x.display_only))x.display_only=Array(x.dates.length).fill(false);
   const keys=['open','high','low','close','volume'];
   for(const r of [...res.rows].sort((a,b)=>String(a.date).localeCompare(String(b.date)))){
     const k=analysisKey(r.date),b=r.bar;
     if(k<=cut||k.slice(0,10)!==day||!b||!keys.every(a=>Number.isFinite(b[a]))||Math.min(b.open,b.high,b.low,b.close,b.volume)<=0||b.high<Math.max(b.open,b.close)||b.low>Math.min(b.open,b.close))continue;
     let i=x.dates.findIndex(v=>analysisKey(v)===k);
     if(i>=0){if(!x.display_only[i]||x.volume[i]>b.volume||(!x.partial[i]&&r.partial))continue;}
     else {i=x.dates.findIndex(v=>analysisKey(v)>k);if(i<0)i=x.dates.length;x.dates.splice(i,0,r.date);x.display_only.splice(i,0,true);x.partial.splice(i,0,true);for(const a of [...keys,'ema20','ema50'])if(Array.isArray(x[a]))x[a].splice(i,0,null);}
     for(const a of keys)x[a][i]=b[a];x.partial[i]=!!r.partial;changed=true;
   }
   if(changed){for(let i=0;i<x.dates.length;i++)if(x.display_only[i])updateEmaOnCurrent(x,i);
     if(byId('chartEnd'))byId('chartEnd').textContent=`분석 주기 · ${periodStamp(x.dates.at(-1))}`;
     requestAnimationFrame(render);}
   return changed;
 }
 async function pollAnalysis(id){
   if(serial!==id||document.hidden||!base||base.source!=='kis'||window.NOVA_PREVIEW_DATA)return;
   const session=await marketSession();if(serial!==id||document.hidden||!base)return;
   const stamp=String(session.as_of||'');const phase=stamp.slice(0,10)+'/'+(session.is_open?'open':session.status==='UNKNOWN'?'unknown':stamp.slice(11,16)>='18:00'?'settled':'closed');
   if(!session.is_open&&session.status!=='UNKNOWN'&&analysisPhase===phase){scheduleLive(id,60000);return;}
   if(livePending){scheduleLive(id);return;}
   livePending=true;const ctrl=new AbortController();liveController=ctrl;
   const timeout=setTimeout(()=>ctrl.abort(),38000);let delay=20000;
   try{
     const qs=new URLSearchParams({symbol:base.symbol,mode:base.mode});
     const response=await fetch('/api/chart/analysis-live?'+qs,{headers:getAuth(),credentials:'same-origin',cache:'no-store',signal:ctrl.signal});
     if(!response.ok)throw new Error(`HTTP ${response.status}`);
     const data=await response.json();if(serial!==id||ctrl.signal.aborted)return;
     const updated=applyAnalysisRows(data);analysisPhase=phase;
     liveStatus(`${updated?'● KIS 차트 전용 봉 갱신':'KIS 당일 추가 봉 미확인 또는 동일 봉'} · AI 완료봉 ${periodStamp(base.chart.dates.at(-1),true)} 유지${data.calendar_verified===false?' · 거래일 달력 미확인':''}`,updated?'active':'unavailable');
     if(!session.is_open&&session.status!=='UNKNOWN')delay=60000;
   }catch(e){if(serial===id&&!ctrl.signal.aborted)liveStatus(`분석주기 차트 조회 실패 · ${e.message} · 기존 봉 유지`,'unavailable');delay=60000;}
   finally{clearTimeout(timeout);if(liveController===ctrl){liveController=null;livePending=false;}if(serial===id&&!liveController)scheduleLive(id,delay);}
 }
 async function pollLive(id){
   if(timeframe==='analysis'){await pollAnalysis(id);return;}
   if(serial!==id||document.hidden||!base||timeframe==='analysis'||(provider!=='kis'&&base.source!=='kis'))return;
   const session=await marketSession();
   if(serial!==id||document.hidden||!base)return;
   if(!session.is_open&&session.status!=='UNKNOWN'){
     if(kiwoomSocket||kiwoomStatusRequest)kiwoomStop('정규장 종료 · KIS REST 유지');
     const stamp=String(session.as_of||'');
     const phase=stamp.slice(0,10)+'/'+(stamp.slice(11,16)>='18:00'?'settled':session.close_kst&&stamp.slice(11,16)>=session.close_kst?'postclose':'closed');
     if(timeframe==='1d'&&session.calendar_verified&&lastSessionPhase!==null&&lastSessionPhase!==phase){
       lastSessionPhase=phase;
       void selectPeriod(true);return;
     }
     if(session.calendar_verified)lastSessionPhase=phase;
     liveStatus(`${session.reason||'정규장 종료'} · KRX 정규장 자동 갱신 대기 · 마지막 확인 봉 유지`);
     scheduleLive(id,60000);return;
   }
   if(session.is_open){lastSessionPhase=String(session.as_of||'').slice(0,10)+'/open';void autoKiwoom(id,session);}
   else if(kiwoomSocket||kiwoomStatusRequest)kiwoomStop('정규장 확인 불가 · KIS REST 유지');
   if(livePending){scheduleLive(id);return;}
   livePending=true;
   const ctrl=new AbortController();liveController=ctrl;
   const timeout=setTimeout(()=>ctrl.abort(),38000);
   liveStatus(`${timeframeLabel[timeframe]} KIS 장중 봉 조회 중 · 20초 REST 갱신`, 'pending');
   let needsRetry=true;
   try{
     const qs=new URLSearchParams({symbol:base.symbol,timeframe});
     const resp=await fetch('/api/chart/live?'+qs,{headers:getAuth(),cache:'no-store',credentials:'same-origin',signal:ctrl.signal});
     const json=await resp.json().catch(()=>({}));
     if(!resp.ok)throw new Error(typeof json.detail==='string'?json.detail:`HTTP ${resp.status}`);
     if(serial!==id||ctrl.signal.aborted)return;
     const stamp=String(json.retrieved_at||'').replace('T',' ').slice(0,19);
     if(json.available&&applySnapshot(json)){
       liveStatus(`● KIS REST 장중 봉 갱신 · ${stamp} KST · 20초 간격 · WebSocket 아님${json.calendar_verified===false?' · 거래일 달력 미확인(차트 전용)':''}`, 'active');
     }else{
       liveStatus(`${json.reason||'새로운 현재 봉 미확인'} · 최근 조회 ${stamp||'미확인'} · 과거 봉 유지`, 'unavailable');
     }
   }catch(e){
     if(serial===id&&!ctrl.signal.aborted){
       liveStatus(`KIS 장중 연결 실패 · ${e.message} · 시세 최신성 미확인`,'unavailable');
       // Bad credentials and revoked permissions are not retried every 20s.
       if(/HTTP (401|403|503)|앱 키가 미설정/.test(e.message))needsRetry=false;
     }
   }finally{
     clearTimeout(timeout);
     if(liveController===ctrl){liveController=null;livePending=false;}
     if(needsRetry&&serial===id&&(!liveController))scheduleLive(id);
   }
 }
 function chartHistorySource(data,displayProvider){
   if(data.is_demo)return 'demo';
   return displayProvider==='kis'?'kis':data.source;
 }
 function startLive(id){
   if(historical||datePending||timeframe==='5분'||timeframe==='15분')return;
   if(base?.is_demo){
     liveStatus('가상 시세 · 실시간 연결 없음');return;
   }
   if(!base||(timeframe==='analysis'?base.source!=='kis':provider!=='kis'&&base.source!=='kis')||window.NOVA_PREVIEW_DATA){
     liveStatus('기존 과거봉 표시 · KIS 연결을 선택하면 장중 20초 REST 갱신');return;
   }
   void pollLive(id);
 }
 function getResearchRows(){
   if(historical?.replay)return historical.replay.observations;
   if(historical&&(historical.asof||historical.symbol!==base?.symbol))return [];
   const r=base?.candle_research;
   return r?.status==='READY'&&Array.isArray(r.observations)?r.observations:[];
 }
 function researchReady(){return (historical?.replay||((!historical||(!historical.asof&&historical.symbol===base?.symbol))&&base?.mode==='스윙')) && ['analysis','1d'].includes(timeframe) && current?.chart && getResearchRows().length>0;}
 function matchedResearch(x,i){
   if(!researchReady()||x.partial?.[i]||x.display_only?.[i])return null;
   const day=chartDate(x.dates[i]),r=researchLookup.get(day);
   if(historical?.replay)return current?.chart===x&&r?.completed===true&&r.price_close===x.close[i]?r:null;
   const b=base?.chart;if(!b)return null;
   if(!r||r.completed!==true||!Number.isFinite(r.price_close))return null;
   const idx=b.dates.findIndex(t=>chartDate(t)===day);
   if(idx<0||b.partial?.[idx]||b.display_only?.[idx])return null;
   const same=(a,z)=>Number.isFinite(a)&&Number.isFinite(z)&&Math.abs(a-z)<=Math.max(1e-6,Math.abs(z)*1e-8);
   if(!['open','high','low','close','volume'].every(key=>same(x[key]?.[i],b[key]?.[idx]))||!same(r.price_close,b.close[idx]))return null;
   return r;
 }
 function directional(r){return (r?.baseline==='BUY'&&enabled('legacyBuyOverlay'))||(r?.baseline==='SELL'&&enabled('legacySellOverlay'))||(r?.five_core==='BUY'&&enabled('fiveCoreOverlay'));}
 function signalChartSummary(x,start=0,end=x.dates.length){
   const rows=getResearchRows(),total=rows.filter(directional).length;
   let inRange=0,matched=0,marks=0;
   for(let i=start;i<end;i++){
     const r=researchLookup.get(chartDate(x.dates[i]));if(directional(r))inRange++;
     const exact=matchedResearch(x,i);if(exact){matched++;if(directional(exact))marks++;}
   }
   return {total,inRange,matched,marks};
 }
 function shouldUseAnalysisSignalChart(x){
   if(timeframe!=='1d'||base?.mode!=='스윙'||base?.is_demo!==false||!byId('candleChartOverlay')?.checked)return false;
   const s=signalChartSummary(x);
   return s.total>0&&s.marks===0;
 }
 function chartDate(s){return String(s||'').slice(0,10);}
 function makeResearchElement(tag,klass,text){
   const el=document.createElement(tag);if(klass)el.className=klass;
   if(text!==undefined)el.textContent=text;return el;
 }
 function resetResearch(){
   researchLookup=new Map();
   const rows=getResearchRows();
   for(const o of rows)researchLookup.set(o.date,o);
   const sel=byId('candleResearchDate');if(sel){
     sel.replaceChildren();
     sel.append(makeResearchElement('option','',rows.length?'차트에서 날짜를 선택하세요':'분석 자료 없음'));
     sel.firstChild.value='';
     for(const o of [...rows].reverse()){
       const option=makeResearchElement('option','',`${o.date} · 13역할 ${o.baseline==='BUY'?'매수':o.baseline==='SELL'?'매도':'관망'}${o.five_core==='BUY'?' / 5-Core 매수':''}`);
       option.value=o.date;sel.append(option);
     }
   }
   const status=byId('candleResearchStatus');
   const r=historical?.replay||(historical&&(historical.asof||historical.symbol!==base?.symbol)?null:base?.candle_research);
   if(status)status.textContent=historical?.replay?`KRX 과거 재계산 ${rows.length}개 봉 · 실제 당시 발송 기록 아님`:r?.status==='READY'?
     `과거 완료 일봉 ${rows.length}개 분석 · 분석 주기와 일봉에서 동일 완료봉(OHLCV 일치)에만 신호를 표시합니다. 5-Core 시장지수 ${r.market_reference_status==='READY'?'조회 가능':'미확인'}.`:
     `과거 캔들 연구 ${r?.reason||'자료가 아직 없습니다.'}`;
   const roles=byId('candleResearchRoleStats');if(roles){roles.replaceChildren();
     for(const a of r?.role_statistics||[]){
       const item=makeResearchElement('div','candle-role-item');
       const strong=makeResearchElement('strong','',a.role);
       const note=a.kind==='risk_veto'?'위험 차단 역할 · 적중률 산출 대상 아님':
         `${a.kind==='derived'?'재집계 역할 · ':''}매수 ${a.buy_count}회 · 매도 ${a.sell_count}회 · 평가 ${a.directional_samples}회 · ${a.directional_hit_pct==null?'표본 부족':a.directional_hit_pct.toFixed(1)+'% 방향 적중'}`;
       item.append(strong,makeResearchElement('span','',note));roles.append(item);
     }
   }
   showResearch(null);
 }
 function showResearch(date){
   const result=byId('candleResearchResult'),votes=byId('candleResearchVotes');
   const status=byId('candleResearchStatus'),select=byId('candleResearchDate');
   if(!result||!votes)return;
   result.replaceChildren();votes.replaceChildren();result.hidden=true;
   if(!researchReady()){
     if(historical&&(historical.asof||historical.symbol!==base?.symbol)){if(status)status.textContent='과거 고정 차트 · 당시 AI 재계산 없음';if(select)select.disabled=true;return;}
     if(status&&base?.candle_research?.status==='READY')status.textContent=`분석 완료봉의 신호만 검증합니다. '과거 신호 보기'를 눌러 주세요. ${getResearchRows().length}개 기록 준비됨.`;
     if(select)select.disabled=true;
     return;
   }
   if(select)select.disabled=false;
   const idx=current.chart.dates.findIndex(x=>chartDate(x)===date);
   const r=idx<0?null:matchedResearch(current.chart,idx);
   if(!r){if(status)status.textContent='분석 주기 또는 일봉의 일치하는 완료봉을 선택하세요. 봉 자료가 다르면 신호를 표시하지 않습니다.';return;}
   if(select)select.value=r.date;
   if(status)status.textContent=`${r.date} 완료봉 · 당시 13개 역할 판단 및 연구용 5-Core 결과 (나중 가격 정보는 성과 평가에만 사용)`;
   const dir=s=>s==='BUY'?'매수':s==='SELL'?'매도':s==='HOLD'?'관망':'미확인';
   const heading=makeResearchElement('strong','',`${r.date} · 13역할 ${dir(r.baseline)} / 5-Core ${dir(r.five_core)}`);
   const k=makeResearchElement('p','','13역할: 매수 '+r.buy_votes+' · 매도 '+r.sell_votes+' · 관망 '+r.hold_votes+(r.risk_veto?' · 위험 차단 발동':''));
   const core=makeResearchElement('p','',r.five_core_status==='READY'?
      '5-Core 조건은 아래에서 확인할 수 있습니다.':'5-Core: 동일 날짜의 전일 시장지수 자료 미확인 · 신호 판단 보류');
   const move=historical?.replay?'고정 연구 규칙 재계산 · 미래 수익률·당시 발송 기록 아님':r.outcome_status==='EVALUATED'&&typeof r.price_change_pct_t5==='number'?
      `이후 가격: 다음 거래일 시가 ${fmt(r.next_open)} → 5거래일 뒤 종가 ${fmt(r.exit_close_t5)} · ${r.price_change_pct_t5>0?'+':''}${r.price_change_pct_t5.toFixed(2)}% (수수료 제외 가격 변화)`:
      '5거래일 후 평가 대기 · 미래 결과를 임의 보충하지 않습니다.';
   const resultRow=makeResearchElement('p','',move);
   result.append(heading,k,core,resultRow);
   if(r.baseline==='BUY'&&typeof r.hypothetical_buy_net_pct_t5==='number')result.append(makeResearchElement('p','',`13역할 BUY 가상 1회 거래 순변화: ${r.hypothetical_buy_net_pct_t5>0?'+':''}${r.hypothetical_buy_net_pct_t5.toFixed(2)}% · 실제 주문 아님`));
   if(r.baseline==='SELL')result.append(makeResearchElement('p','',`13역할 SELL은 보유축소 검토이며 공매도 진입·이익으로 계산하지 않습니다.`));
   if(r.five_core_checks?.length){
     const box=makeResearchElement('div','candle-checks');
     for(const c of r.five_core_checks)box.append(makeResearchElement('span','',`${c.pass?'✓':'—'} ${c.label}: ${c.detail}`));
     result.append(box);
   }
   for(const v of r.vote_details||[]){
     const item=makeResearchElement('div','candle-role-item');
     const label=makeResearchElement('strong','',`${v.role} · ${dir(v.direction)}`);
     const reason=makeResearchElement('span','',v.reason+(v.kind==='derived'?' · 앞선 역할 결과 재집계':v.kind==='risk_veto'?' · 매수 차단용':' '));
     item.append(label,reason);votes.append(item);
   }
   result.hidden=false;
 }
 function dateStatus(message){const el=byId('candleDateStatus');if(el)el.textContent=message;}
 function validDay(day){
   if(typeof day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(day))return false;
   const t=new Date(day+'T00:00:00Z');return Number.isFinite(+t)&&t.toISOString().slice(0,10)===day;
 }
 function dateWindow(data,day,span,asof,symbol){
   if(!valid(data)||data.symbol!==symbol)throw Error('해당 종목의 일봉 자료가 없습니다.');
   const x=data.chart;
   const available=x.dates.map((d,i)=>({d:chartDate(d),i})).filter(r=>validDay(r.d)&&!x.partial?.[r.i]&&!x.display_only?.[r.i]);
   if(!available.length||available.some((r,i)=>i&&r.d<=available[i-1].d)||day<available[0].d||day>chartDate(x.dates.at(-1)))throw Error('불러온 일봉 범위 밖입니다.');
   const i=available.findLastIndex(r=>r.d<=day);
   if(i<0||(Date.parse(day)-Date.parse(available[i].d))/86400000>7)throw Error('가까운 완료 일봉이 없습니다.');
   const a=available.slice(Math.max(0,i-span),i+(asof?1:span+1));
   const chart=Object.fromEntries(Object.entries(x).filter(([k,v])=>Array.isArray(v)&&v.length===x.dates.length).map(([k,v])=>[k,a.map(r=>v[r.i])]));
   chart.dates=a.map(r=>r.d);
   if(!valid({chart}))throw Error('표시 가능한 완료 일봉이 부족합니다.');
   return {status:'READY',symbol,requested_day:day,selected_day:available[i].d,source:'LOADED_DAILY',chart_timeframe:'1d',chart,asof,research_only:true,calendar_verified:false,orders_enabled:false,before:a.filter(r=>r.d<available[i].d).length,after:a.filter(r=>r.d>available[i].d).length};
 }
 function validateArchive(r,symbol,day,span,asof){
   if(!r||r.status!=='READY'||r.symbol!==symbol||r.requested_day!==day||r.asof!==asof||r.orders_enabled!==false||r.research_only!==true||r.calendar_verified!==false||r.source!=='KRX_ARCHIVE'||!validDay(r.selected_day)||r.selected_day>day||!valid(r))throw Error('과거 조회 응답 불일치');
   const ds=r.chart.dates;
   if(ds.some((d,i)=>!validDay(d)||(i>0&&d<=ds[i-1]))||!ds.includes(r.selected_day)||ds.length>2*span+1||ds.filter(d=>d<r.selected_day).length!==r.before||ds.filter(d=>d>r.selected_day).length!==r.after||r.before>span||r.after>(asof?0:span)||r.chart.partial?.some(Boolean))throw Error('과거 일봉 범위 불일치');
   return r;
 }
 function validateWindowSignals(s,dates){
   if(!s||s.status!=='READY'||s.research_only!==true||s.price_verified!==false||!['READY','UNAVAILABLE'].includes(s.pro_status)||!Array.isArray(s.energy)||!Array.isArray(s.pro))return null;
   const keys=new Set(dates.map(d=>d.replace(/-/g,'')));
   if(s.energy.some(d=>!keys.has(d))||new Set(s.energy).size!==s.energy.length||s.pro.some(d=>!s.energy.includes(d))||new Set(s.pro).size!==s.pro.length||(s.pro_status==='UNAVAILABLE'&&s.pro.length))return null;
   const ai=s.ai_v3;
   const ok=s.ai_v3_status==='READY'&&Array.isArray(ai)&&new Set(ai.map(r=>r?.day)).size===ai.length&&ai.every(r=>r&&s.pro.includes(r.day)&&['LEARNED_FILTER','BASELINE_FALLBACK'].includes(r.mode));
   return {...s,ai_v3_status:ok?'READY':'UNAVAILABLE',ai_v3:ok?ai:[]};
 }
 const PPS_LANES=['atr','energy','pro','core_eligible_scope'];
 const PPS_LABELS={atr:'ATR + PPS',energy:'ENERGY + PPS',pro:'ENERGY PRO + PPS',core_eligible_scope:'5-Core 연구 범위 + PPS'};
 function validatePpsWindow(p,symbol,dates){
   if(!p||p.symbol!==symbol||p.research_only!==true||p.price_verified!==false||p.orders_enabled!==false||!['READY','PARTIAL','UNAVAILABLE'].includes(p.status)||!Array.isArray(p.covered_days)||!Array.isArray(p.rows))return null;
   const keys=new Set(dates.map(d=>d.replace(/-/g,''))),covered=new Set(p.covered_days),seen=new Set();
   if(covered.size!==p.covered_days.length||p.covered_days.some(d=>!keys.has(d))||p.status!==(covered.size===keys.size&&keys.size?'READY':covered.size?'PARTIAL':'UNAVAILABLE'))return null;
   for(const r of p.rows){
     if(!r||!covered.has(r.day)||seen.has(r.day)||!Array.isArray(r.lanes)||!r.lanes.length||new Set(r.lanes).size!==r.lanes.length||r.lanes.some(k=>!PPS_LANES.includes(k)))return null;
     const f=r.features;
     if(!f||!['p20','p120','atr_pct','vr','dist_atr','peer_rs'].every(k=>Number.isFinite(f[k]))||!['p20','p120','peer_rs'].every(k=>f[k]>=0&&f[k]<=1)||f.atr_pct<=0||f.vr<=0)return null;
     const score=[f.vr>=1.1,f.atr_pct<=.04,f.peer_rs>=.7,f.dist_atr>=0&&f.dist_atr<=1.5].filter(Boolean).length;
     if(score!==r.score||r.lanes.some(k=>k==='core_eligible_scope'?!(f.p120>=.9&&score>=3):!(f.p120>1/3&&f.p120<=2/3&&f.p20>2/3&&f.peer_rs>=.7)))return null;
     seen.add(r.day);
   }
   return p;
 }
 let ppsDaily=null,ppsPending=null;
 function ppsDailyKey(x){
   if(!x||historical||datePending||window.NOVA_PREVIEW_DATA||base?.is_demo!==false||base?.publicExample||current?.chart!==x||!['1d','analysis'].includes(timeframe)||(timeframe==='analysis'&&base.mode!=='스윙')||!/^[0-9A-Z]{6}\.K[SQ]$/.test(base.symbol))return null;
   const ds=x.dates.map((d,i)=>!x.partial?.[i]&&!x.display_only?.[i]?chartDate(d):null).filter(d=>d&&validDay(d)&&d<='2026-12-29'&&d>='2024-07-01');
   if(!ds.length)return null;
   const end=ds.at(-1),lo=new Date(end+'T00:00:00Z');lo.setUTCDate(lo.getUTCDate()-369);
   const start=[ds[0],lo.toISOString().slice(0,10)].sort().at(-1);
   return {symbol:base.symbol,start,end,key:[base.symbol,start,end].join('/')};
 }
 function dailyPps(x){
   const k=ppsDailyKey(x);return k&&ppsDaily?.key===k.key?ppsDaily.data:null;
 }
 function requestDailyPps(x){
   const k=ppsDailyKey(x);
   if(!k||!byId('ppsChartOverlay')?.checked||ppsDaily?.key===k.key||ppsPending?.key===k.key)return;
   ppsPending?.controller.abort();
   const controller=new AbortController(),pending={key:k.key,controller};
   ppsPending=pending;
   const timer=setTimeout(()=>controller.abort(),12000);
   void (async()=>{
     let data=null;
     try{
       const params=new URLSearchParams({symbol:k.symbol,start:k.start,end:k.end});
       const resp=await fetch('/api/research/pps-daily-chart?'+params,{headers:getAuth(),credentials:'same-origin',cache:'no-store',signal:controller.signal});
       if(!resp.ok)throw Error('PPS unavailable');
       const p=await resp.json();
       if(p.version!=='NOVA-PPS-DAILY-CHART-V1'||p.start!==k.start||p.end!==k.end||p.source_cutoff!=='2026-12-29'||!Array.isArray(p.covered_days)||!Array.isArray(p.rows)||p.covered_days.length>370||p.covered_days.some(d=>typeof d!=='string'||!/^\d{8}$/.test(d)||d<k.start.replace(/-/g,'')||d>k.end.replace(/-/g,''))||p.status!==(p.covered_days.length?'AVAILABLE':'UNAVAILABLE'))throw Error('PPS identity');
       data=validatePpsWindow({...p,status:p.covered_days.length?'READY':'UNAVAILABLE'},k.symbol,p.covered_days);
     }catch{}finally{
       clearTimeout(timer);
       if(ppsPending===pending){ppsPending=null;ppsDaily={key:k.key,data};if(ppsDailyKey(current?.chart)?.key===k.key)render();}
     }
   })();
 }
 function ppsAt(x,i){
   if(window.NOVA_PREVIEW_DATA||current?.chart!==x||!byId('ppsChartOverlay')?.checked||x.partial?.[i]||x.display_only?.[i])return null;
   const p=historical?(timeframe==='1d'?historical.pps:null):dailyPps(x);
   return p?.rows.find(r=>r.day===chartDate(x.dates[i]).replace(/-/g,''))||null;
 }
 function validateReplay(r,chart){
   if(!r||r.status!=='READY'||r.research_only!==true||r.method!=='KRX_CONTIGUOUS_FIXED_RULES_V1'||!Array.isArray(r.observations)||r.observation_count!==r.observations.length)return null;
   const ix=new Map(chart.dates.map((d,i)=>[d,i]));let last='';
   for(const x of r.observations){
     if(!x||!ix.has(x.date)||x.date<=last||x.completed!==true||x.price_close!==chart.close[ix.get(x.date)]||!['BUY','SELL','HOLD'].includes(x.baseline)||!['READY','UNAVAILABLE','INSUFFICIENT'].includes(x.five_core_status)||!['BUY','HOLD',null].includes(x.five_core)||(x.five_core_status==='READY')!==(x.five_core!==null)||x.outcome_status!=='NOT_COMPUTED')return null;
     last=x.date;
   }
   return r;
 }
 function validateAtrDates(r,dates){
   if(r.atr_status!=='READY'||!Array.isArray(r.atr_dates))return null;
   const valid=new Set(dates.map(d=>d.replace(/-/g,'')));
   return new Set(r.atr_dates).size===r.atr_dates.length&&r.atr_dates.every(d=>valid.has(d))?r.atr_dates:null;
 }
 function quoteVisibility(active){
   for(const id of ['v45ChartQuote','candleLiveDataNote']){const el=byId(id);if(el)el.hidden=active;}
   const el=byId('candleArchiveQuote');if(el)el.hidden=!active;
 }
 function leaveDateMode(){
   document.body?.classList?.remove('terminal-archive');
   resetArchiveGesture();historical=null;datePending=false;latestDaily=null;quoteVisibility(false);
   const identity=byId('chartStockIdentity');if(identity&&savedIdentity!==null)identity.textContent=savedIdentity;
   savedIdentity=null;
 }
 async function jumpDate(day,symbol=null,asof=false,signal=null){
   install();
   symbol=symbol||historical?.symbol||base?.symbol;
   const span=signal?30:Number(byId('candleDateSpan')?.value||60);asof=signal?false:asof===true;
   if(base?.publicExample && (!symbol || symbol==='DEMO')){
     if(!validDay(day)){dateStatus('예시 범위 안의 날짜를 선택하세요.');return false;}
     try{
       const result=dateWindow(base,day,span,asof,'DEMO');
       stopLive();serial++;timeframe='1d';byId('candleTimeframe').value='1d';
       setCurrent({...base,chart:result.chart});
       hovered=result.chart.dates.indexOf(result.selected_day);visible=result.chart.dates.length;
       exampleMarker=exampleEvents.includes(hovered)?hovered:null;
       byId('candleDateJump').value=result.selected_day;
       dateStatus('예시 기준일 '+result.selected_day+' · 이전 '+result.before+' / 이후 '+result.after+'봉');
       render();return true;
     }catch(e){dateStatus(e.message);return false;}
   }
   if(!validDay(day)||day<'2023-11-27'||!symbol||!/^[0-9A-Z]{6}\.K[SQ]$/.test(symbol)||![30,60,120].includes(span)){dateStatus('종목과 유효한 날짜를 선택하세요.');return false;}
   if(window.NOVA_PREVIEW_DATA){dateStatus('오프라인 데모에서는 과거 원본 조회를 지원하지 않습니다.');return false;}
   if(!historical&&!datePending){
     if(current&&timeframe==='1d')latestDaily=current;
     else if(base?.mode==='스윙')latestDaily=base;
   }
   stopLive();if(request){request.abort();request=null;}
   const id=++serial;datePending=true;
   const ctrl=new AbortController();request=ctrl;
   const timer=setTimeout(()=>ctrl.abort(),45000);
   const input=byId('candleDateJump');if(input)input.value=day;
   dateStatus(symbol+' · '+day+' 과거 일봉 조회 중');
   if(signal&&byId('terminalNotice'))byId('terminalNotice').textContent='신호 발생일 '+day+' 원본 조회 중';
   try{
     let r;
     if(signal){
       const qs=new URLSearchParams({symbol,day});
       const resp=await fetch('/api/chart/signal-date?'+qs,{headers:getAuth(),credentials:'same-origin',cache:'no-store',signal:ctrl.signal});
       if(!resp.ok)throw Error(resp.status===404?'신호 발생일의 원본 일봉이 없습니다.':'신호 발생일 조회 실패 (HTTP '+resp.status+')');
       r=validateArchive(await resp.json(),symbol,day,span,false);
       if(r.selected_day!==day||!r.chart.dates.includes(day))throw Error('신호 발생일 불일치');
     }else if(day<='2026-11-25'){
       const qs=new URLSearchParams({symbol,day,span:String(span),asof:String(asof)});
       const resp=await fetch('/api/chart/archive-date?'+qs,{headers:getAuth(),credentials:'same-origin',cache:'no-store',signal:ctrl.signal});
       if(!resp.ok)throw Error(resp.status===404?'선택일의 종목 원본 일봉이 없습니다.':resp.status===429?'다른 과거 조회가 진행 중입니다.':'과거 원본 조회 실패 (HTTP '+resp.status+')');
       r=validateArchive(await resp.json(),symbol,day,span,asof);
     }else{
       r=dateWindow(latestDaily,day,span,asof,symbol);
     }
     if(id!==serial||ctrl.signal.aborted)return false;
     const identity=byId('chartStockIdentity');if(identity&&savedIdentity===null)savedIdentity=identity.textContent;
     resetArchiveGesture();historical={symbol,asof,day:r.selected_day,signalNotice:signal?'신호 발생일 '+day+' · '+signal.labels.join(' + ')+' · 검색 기록 기준 / 이전 '+r.before+' · 이후 '+r.after+'거래일 · 사후 가격 확인용':'',signals:validateWindowSignals(r.signals,r.chart.dates),replay:validateReplay(r.replay,r.chart),atrDates:validateAtrDates(r,r.chart.dates),pps:validatePpsWindow(r.pps_signals,symbol,r.chart.dates)};datePending=false;timeframe='1d';
     const tf=byId('candleTimeframe');if(tf)tf.value='1d';
     if(identity)identity.textContent=symbol+' · 과거 일봉 조회';
     current={symbol,chart:r.chart,chart_timeframe:'1d',mode:'스윙',is_demo:false};
     document.body?.classList?.add('terminal-archive');
     if(byId('terminalNotice'))byId('terminalNotice').textContent=historical.signalNotice;
     quoteVisibility(true);const quote=byId('candleArchiveQuote');if(quote)quote.textContent=symbol+' · '+r.selected_day+' 기준 종가 '+fmt(r.chart.close[r.chart.dates.indexOf(r.selected_day)])+'원 · 과거 자료';
     visible=r.chart.dates.length;offset=0;hovered=r.chart.dates.indexOf(r.selected_day);
     resetResearch();
     liveStatus('과거 고정 차트 · 장중 갱신 일시 중지');
     setStatus('과거 일봉 · '+(r.source==='KRX_ARCHIVE'?'KRX 원본':'기존 조회 완료봉')+' · 실전 판단과 분리');
     if(byId('chartEnd'))byId('chartEnd').textContent='기준일 '+r.selected_day;
     dateStatus('요청 '+day+' → 표시 '+r.selected_day+(day!==r.selected_day?' (직전 확인 일봉·휴장 여부 미검증)':'')+' · 이전 '+r.before+' / 이후 '+r.after+'봉'+(r.missing_stock_sessions?' · 종목 자료 누락 '+r.missing_stock_sessions+'일':'')+(asof?' · 선택일 이후 숨김, AI 재계산 아님':' · 과거 가격 확인용'));
     render();void window.NOVAEnergyHistory?.load?.();
     return true;
   }catch(e){
     if(id===serial){datePending=false;const msg=e.name==='AbortError'?'과거 조회 시간이 초과되었습니다.':e.message;dateStatus(msg);if(signal){blank(msg);window.NOVATerminal?.clear(msg,window.NOVAConnect?.stockName?.(symbol)||symbol);}else if(!historical)startLive(id);}
     return false;
   }finally{clearTimeout(timer);if(request===ctrl)request=null;}
 }
 function chooseResearchDate(day){
   if(!researchReady())return;
   const idx=current.chart.dates.findIndex(x=>chartDate(x)===day);
   if(idx<0){showResearch(null);return;}
   const n=current.chart.dates.length;
   if(idx<n-offset-visible)offset=clamp(n-idx-visible,0,Math.max(0,n-visible));
   if(idx>=n-offset)offset=clamp(n-1-idx,0,Math.max(0,n-visible));
   hovered=idx;showResearch(day);render();
 }
 function chartFlowSymbol(){
   if(historical||datePending||!base||base.is_demo!==false||base.publicExample||!current||current.symbol!==base.symbol||!/^\d{6}\.K[SQ]$/.test(String(base.symbol||'')))return '';
   return base.symbol;
 }
 function syncChartFlowLink(){const s=chartFlowSymbol();const b=byId('chartOpenInvestorFlow');if(b)b.disabled=!s;window.NOVAFlow?.chartSymbolChanged(s);}
 function blank(msg){
   showChartProExplanation();
   window.NOVAChartPreview?.close();
   current=null;hovered=null;exampleMarker=null;exampleEvents=[];syncChartFlowLink();
   const title=base?.is_demo?'가상 종목':base?.symbol?(window.NOVAConnect?.stockName?.(base.symbol)||base.symbol.slice(0,6)):'차트';
   window.NOVATerminal?.clear(msg,title);
   resetResearch();
   const canvas=byId('candleCanvas');if(canvas){const ctx=canvas.getContext('2d');ctx?.clearRect(0,0,canvas.width,canvas.height);}
   if(byId('candleDetails'))byId('candleDetails').textContent=msg;
   if(byId('chartEnd'))byId('chartEnd').textContent='—';
 }
 function periodStamp(s,detail=false){
   const t=String(s||'').replace('T',' ');
   const selected=current?.chart_timeframe||'analysis';
   if(selected==='1y')return t.slice(0,4)+'년';
   if(selected==='1mo')return t.slice(0,7);
   if(selected==='1w')return t.slice(0,10)+(detail?' 시작 주':'');
   if(selected==='1d'||current?.mode==='스윙')return t.slice(0,10);
   return detail?t.slice(0,16):t.slice(5,16);
 }
 function range(){const x=current.chart,n=x.dates.length,cnt=Math.min(visible,n),end=Math.max(0,n-offset),start=Math.max(0,end-cnt);return {x,n,start,end,cnt:end-start};}
 function zoomTo(target,anchor=null,fraction=null){
   if(!current)return;
   const {n,start,cnt}=range(),min=Math.min(signalChart()?2:5,n);
   const index=anchor??(hovered!=null&&hovered>=start&&hovered<start+cnt?hovered:start+(cnt-1)/2);
   const f=fraction??clamp((index-start+.5)/Math.max(1,cnt),0,1);
   visible=clamp(Math.round(target),min,Math.min(125,n));
   const first=clamp(Math.round(index+.5-f*visible),0,n-visible);
   offset=n-first-visible;
   render();
 }
 function gestureAnchor(px){
   const {start,cnt}=range(),canvas=byId('candleCanvas');
   const f=clamp((px-canvas.getBoundingClientRect().left-10)/Math.max(1,canvas.clientWidth-74),0,1);
   return {index:start+f*cnt-.5,f};
 }
 // Full-window panning has no off-screen candles. Open a smaller viewport
 // on the first deliberate drag, then pan in the requested direction.
 function panSignal(dist,gesture,canvas){
   if(!signalChart()||!current||Math.abs(dist)<6&&!gesture.moved)return;
   gesture.moved=true;
   const n=current.chart.dates.length;
   if(gesture.count>=n&&n>2){
     const count=Math.max(2,Math.round(n*.67));
     visible=count;
     gesture.count=count;
     gesture.base=clamp(Math.round((n-count)/2),0,n-count);
   }
   offset=clamp(Math.round(gesture.base+dist*gesture.count/Math.max(1,canvas.clientWidth-74)),0,Math.max(0,n-visible));
   render();
 }
 function beginArchivePointer(e,canvas){
   if(!signalChart()||!current||e.pointerType!=='touch')return false;
   e.preventDefault();
   archivePointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
   try{canvas.setPointerCapture(e.pointerId);}catch{}
   if(archivePointers.size===1){
     archiveGesture={type:'pan',x:e.clientX,base:offset,count:range().cnt,moved:false};
   }else if(archivePointers.size===2){
     const [a,b]=archivePointers.values(),anchor=gestureAnchor((a.x+b.x)/2);
     archiveGesture={type:'pinch',distance:Math.max(10,Math.hypot(b.x-a.x,b.y-a.y)),count:range().cnt,...anchor};
   }
   return true;
 }
 function moveArchivePointer(e,canvas){
   if(!archivePointers.has(e.pointerId))return false;
   e.preventDefault();archivePointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
   const g=archiveGesture;if(!g||!current)return true;
   if(g.type==='pinch'&&archivePointers.size>=2){
     const [a,b]=archivePointers.values();zoomTo(g.count*g.distance/Math.max(10,Math.hypot(b.x-a.x,b.y-a.y)),g.index,g.f);
   }else if(g.type==='pan'&&archivePointers.size===1)panSignal(e.clientX-g.x,g,canvas);
   return true;
 }
 function endArchivePointer(e,canvas,cancel=false){
   if(!archivePointers.has(e.pointerId))return false;
   const g=archiveGesture;archivePointers.delete(e.pointerId);
   if(!cancel&&g?.type==='pan'&&!g.moved&&archivePointers.size===0)selectCandle(e.clientX-canvas.getBoundingClientRect().left);
   // A remaining finger after a pinch must not start a tap or jump.
   archiveGesture=null;
   return true;
 }
 function selectCandle(px){
   if(!current)return;
   const canvas=byId('candleCanvas'),{start,cnt}=range();if(!cnt)return;
   const left=10,right=64,width=Math.max(5,canvas.clientWidth-left-right);
   hovered=clamp(start+Math.floor((px-left)/width*cnt),start,start+cnt-1);render();
 }
 function install(){
   const canvas=byId('candleCanvas');if(!canvas||bound)return;
   bound=true;
   byId('chartOpenInvestorFlow')?.addEventListener('click',()=>{const s=chartFlowSymbol();if(s)window.NOVAFlow?.openSymbol(s,{fromChart:true});});
   byId('chartLoadStrength')?.addEventListener('click',()=>{const s=chartFlowSymbol();if(s)void window.NOVAFlow?.loadStrength(s);});
   byId('chartLoadFlowGraph')?.addEventListener('click',()=>{const s=chartFlowSymbol();if(s)void window.NOVAFlow?.loadChartFlow(s);});
   byId('tvCompareOpen')?.addEventListener('click',()=>{
     const data=current;
     const period=timeframe==='analysis'?(data?.mode==='스윙'?'1d':data?.mode):timeframe;
     window.NOVAChartPreview?.open(valid(data)?{chart:data.chart,period,symbol:data.symbol||base?.symbol||'종목',example:!!(data.is_demo||data.publicExample||base?.is_demo||base?.publicExample)}:null);
   });
   const tf=byId('candleTimeframe');if(tf){tf.value=timeframe;tf.addEventListener('change',e=>changeTimeframe(e.target.value));}
   const cp=byId('candleProvider');if(cp){cp.value=provider;cp.addEventListener('change',e=>{
     provider=e.target.value==='kis'?'kis':'analysis';
     try{localStorage.setItem('nova4-chart-provider',provider);}catch{}
     selectPeriod();
   });}
   document.addEventListener('visibilitychange',()=>{
     if(document.hidden){stopLive();return;}
     if(base&&(timeframe==='analysis'?base.source==='kis':provider==='kis'||base.source==='kis')){stopLive();startLive(serial);}
   });
   byId('candleMode').addEventListener('change',e=>{mode=e.target.value;render();});
   const jump=byId('candleResearchJump'),chartJump=byId('candleChartExactSignals');const jumpToSignals=()=>{
     document.querySelector('[data-view="analyze"]')?.click();
     timeframe='analysis';const el=byId('candleTimeframe');if(el)el.value='analysis';
     try{localStorage.setItem('nova4-chart-timeframe','analysis');}catch{}
     const researchToggle=byId('candleResearchOverlay'),priceToggle=byId('candleChartOverlay');if(researchToggle)researchToggle.checked=true;if(priceToggle)priceToggle.checked=true;
     void selectPeriod();
   };
   if(jump)jump.onclick=jumpToSignals;if(chartJump)chartJump.onclick=jumpToSignals;
   const toggle=byId('candleResearchOverlay'),chartToggle=byId('candleChartOverlay');
   if(toggle)toggle.addEventListener('change',()=>{if(chartToggle)chartToggle.checked=toggle.checked;render();});
   if(chartToggle)chartToggle.addEventListener('change',()=>{if(toggle)toggle.checked=chartToggle.checked;render();});
   const day=byId('candleResearchDate');if(day)day.addEventListener('change',e=>chooseResearchDate(e.target.value));
   byId('candleDateGo')?.addEventListener('click',()=>void jumpDate(byId('candleDateJump')?.value,null,false));
   byId('candleDateAsOf')?.addEventListener('click',()=>void jumpDate(byId('candleDateJump')?.value,null,true));
   byId('candleDateLatest')?.addEventListener('click',()=>{if(!window.NOVAConnect?.returnFromSignalDate?.())void selectPeriod();});

   for(const id of ['proChartOverlay','aiChartOverlay','legacyBuyOverlay','legacySellOverlay','fiveCoreOverlay','signalExploreKind','riskChartOverlay','ppsChartOverlay'])byId(id)?.addEventListener('change',render);
    for(const [id,d] of [['signalLatest','latest'],['signalPrevious','previous'],['signalNext','next']])byId(id)?.addEventListener('click',()=>navigateSignal(d));
    byId('signalReload')?.addEventListener('click',()=>void window.NOVAEnergyHistory?.load?.(true));
    const expand=byId('chartExpand'),wrap=byId('chartViewport');
    const closeExpand=()=>{wrap?.classList.remove('chart-expanded');if(expand){expand.textContent='차트 크게 보기';expand.setAttribute('aria-expanded','false');}render();};
    expand?.addEventListener('click',()=>{if(wrap?.classList.contains('chart-expanded')){closeExpand();return;}wrap?.classList.add('chart-expanded');expand.textContent='닫기';expand.setAttribute('aria-expanded','true');render();});
    document.addEventListener('keydown',e=>{if(e.key==='Escape'&&wrap?.classList.contains('chart-expanded'))closeExpand();});
    byId('candleZoomIn').onclick=()=>zoomTo(visible*.72);
   byId('candleZoomOut').onclick=()=>zoomTo(visible*1.4);
   byId('candleReset').onclick=()=>{if(!current)return;visible=Math.min(historical?current.chart.dates.length:65,current.chart.dates.length);offset=0;hovered=historical?current.chart.dates.indexOf(historical.day):null;render();};
   canvas.addEventListener('keydown',e=>{
     if(!current)return;
     const n=current.chart.dates.length;
     if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
       e.preventDefault();const {start,end}=range();
       hovered=clamp((hovered==null?end-1:hovered)+(e.key==='ArrowRight'?1:-1),0,n-1);
       if(hovered<start)offset=clamp(offset+1,0,Math.max(0,n-visible));
       if(hovered>=end)offset=clamp(offset-1,0,Math.max(0,n-visible));
       render();
     }else if(e.key==='Home'){e.preventDefault();hovered=null;offset=0;render();}
   });
   canvas.addEventListener('wheel',e=>{e.preventDefault();if(!current)return;const a=gestureAnchor(e.clientX);zoomTo(visible*(e.deltaY>0?1.16:.86),a.index,a.f);},{passive:false});
   canvas.addEventListener('pointerdown',e=>{if(beginArchivePointer(e,canvas)||e.pointerType==='touch')return;
     dragging={x:e.clientX,base:offset,count:current?range().cnt:0,moved:false};canvas.setPointerCapture?.(e.pointerId);});
   canvas.addEventListener('pointermove',e=>{
     if(moveArchivePointer(e,canvas)||!dragging||!current||e.pointerType==='touch')return;
     const dist=e.clientX-dragging.x;if(signalChart()){panSignal(dist,dragging,canvas);return;}if(Math.abs(dist)>6)dragging.moved=true;
     offset=clamp(Math.round(dragging.base+dist*visible/Math.max(1,canvas.clientWidth-74)),0,Math.max(0,current.chart.dates.length-visible));render();
   });
   canvas.addEventListener('pointerup',e=>{if(endArchivePointer(e,canvas)||e.pointerType==='touch')return;if(dragging&&!dragging.moved)selectCandle(e.offsetX);dragging=null;});
   canvas.addEventListener('pointercancel',e=>{if(endArchivePointer(e,canvas,true))return;if(e.pointerType!=='touch')dragging=null;});
   canvas.addEventListener('lostpointercapture',e=>endArchivePointer(e,canvas,true));
   canvas.addEventListener('touchstart',e=>{
     if(signalChart()&&'PointerEvent' in window)return;
     if(e.touches.length===2&&current){const [a,b]=[e.touches[0],e.touches[1]],anchor=gestureAnchor((a.clientX+b.clientX)/2);pinch={distance:Math.max(10,Math.hypot(b.clientX-a.clientX,b.clientY-a.clientY)),base:range().cnt,...anchor};dragging=null;}
     else if(e.touches.length===1){dragging={x:e.touches[0].clientX,base:offset,count:current?range().cnt:0,moved:false};pinch=null;}
   },{passive:true});
   canvas.addEventListener('touchmove',e=>{
     if(!current||signalChart()&&'PointerEvent' in window)return;
     if(e.touches.length===2&&pinch){e.preventDefault();const a=e.touches[0],b=e.touches[1],d=Math.hypot(b.clientX-a.clientX,b.clientY-a.clientY);
       zoomTo(pinch.base*pinch.distance/Math.max(10,d),pinch.index,pinch.f);}
     else if(e.touches.length===1&&dragging){e.preventDefault();const dist=e.touches[0].clientX-dragging.x;
       if(signalChart()){panSignal(dist,dragging,canvas);return;}
       if(Math.abs(dist)>5)dragging.moved=true;
       offset=clamp(Math.round(dragging.base+dist*visible/Math.max(1,canvas.clientWidth-74)),0,Math.max(0,current.chart.dates.length-visible));render();}
   },{passive:false});
   canvas.addEventListener('touchend',e=>{if(signalChart()&&'PointerEvent' in window)return;if(dragging&&!dragging.moved&&e.changedTouches.length){
     const rect=canvas.getBoundingClientRect();selectCandle(e.changedTouches[0].clientX-rect.left);
   }dragging=null;pinch=null;});
   canvas.addEventListener('touchcancel',()=>{dragging=null;pinch=null;});
   if('ResizeObserver'in window)new ResizeObserver(()=>render()).observe(canvas);
   window.addEventListener('resize',render);
 }
 function atrResearchAt(x,i,dateOnly=false){
   if(window.NOVA_PREVIEW_DATA||(!base&&!historical)||!current||!byId('atrChartOverlay')?.checked||!(timeframe==='1d'||(timeframe==='analysis'&&base.mode==='스윙')))return null;
   if(x.partial?.[i]||x.display_only?.[i])return null;
   const day=chartDate(x.dates[i]).replace(/-/g,'');
   if(dateOnly&&historical?.atrDates?.includes(day))return {dateOnly:true};
   const api=window.NOVAATRResearch;return (dateOnly?api?.dateMatch?.(historical?.symbol||base.symbol,chartDate(x.dates[i]).replace(/-/g,''),x,i):api?.match?.(historical?.symbol||base.symbol,chartDate(x.dates[i]).replace(/-/g,''),x,i))||null;
 }
 function enabled(id){return byId(id)?.checked!==false;}
 function energyAt(x,i){
   if(window.NOVA_PREVIEW_DATA||(!historical&&(!base||base.is_demo!==false))||!(timeframe==='1d'||(timeframe==='analysis'&&base?.mode==='스윙'))||x.partial?.[i]||x.display_only?.[i])return {setup:false,selected:false,pro:false,ai:null};
   const day=chartDate(x.dates[i]).replace(/-/g,''),s=historical?.signals;
   const symbol=historical?.symbol||base.symbol;
   const selected=s?s.energy.includes(day):window.NOVAEnergyHistory?.match?.(symbol,x.dates[i],false,false)===true;
   const pro=selected&&(s?.pro_status==='READY'?s.pro.includes(day):window.NOVAEnergyHistory?.matchPro?.(symbol,x.dates[i],false,false)===true);
   const ai=pro?(s?.ai_v3_status==='READY'?s.ai_v3.find(r=>r.day===day)?.mode:window.NOVAEnergyHistory?.aiMode?.(symbol,x.dates[i],false,false)):null;
   return {setup:enabled('energyChartOverlay')&&matchedResearch(x,i)?.energy_setup?.qualified===true,
     selected:enabled('energyChartOverlay')&&selected,pro:enabled('proChartOverlay')&&pro,ai:enabled('aiChartOverlay')?ai:null};
 }
 function chartProExplanation(x,i,start,end){
   if(!Number.isInteger(i)||i<start||i>=end||base?.publicExample||!energyAt(x,i).pro)return '';
   const symbol=historical?.symbol||base?.symbol,day=chartDate(x.dates[i]).replace(/-/g,'');
   return symbol+' · '+chartDate(x.dates[i])+' · '+(window.NOVAEnergyHistory?.explanationText?.(symbol,day)||'판단 근거 미조회 · 기존 연구 신호 유지');
 }
 function showChartProExplanation(text=''){
   const el=byId('candleProExplanation');if(!el)return;
   el.hidden=!text;el.textContent=text;
 }
 function signalNavigation(x,start,end){
   const symbol=historical?.symbol||base?.symbol, api=window.NOVAEnergyHistory;
   const kind=byId('signalExploreKind')?.value||'ai',records=api?.records?.(kind,symbol);
   const date=hovered!=null&&hovered>=start&&hovered<end?chartDate(x.dates[hovered]):historical?.day||chartDate(x.dates[end-1]);
   const anchor=String(date||'').replace(/-/g,'');
   return {symbol,kind,records,anchor,latest:api?.signalTarget?.(records,anchor,'latest'),previous:api?.signalTarget?.(records,anchor,'previous'),next:api?.signalTarget?.(records,anchor,'next')};
 }
 function updateSignalExplorer(x,start,end){
   if(current?.publicExample){
     const anchor=hovered ?? exampleMarker ?? end;
     byId('signalPrevious').disabled=!exampleEvents.some(i=>i<anchor);
     byId('signalNext').disabled=!exampleEvents.some(i=>i>anchor);
     byId('signalLatest').disabled=!exampleEvents.length;
     return;
   }
   const api=window.NOVAEnergyHistory,symbol=historical?.symbol||base?.symbol;
   const daily=timeframe==='1d'||(timeframe==='analysis'&&base?.mode==='스윙');
   const dates=new Set(x.dates.slice(start,end).filter((_,i)=>!x.partial?.[start+i]&&!x.display_only?.[start+i]).map(d=>chartDate(d).replace(/-/g,'')));
   for(const [kind,id,toggle] of [['energy','energyCount','energyChartOverlay'],['pro','proCount','proChartOverlay'],['ai','aiCount','aiChartOverlay']]){
     const rows=api?.records?.(kind,symbol),el=byId(id);
     if(!el)continue;
     const inline=historical?.signals;
     const inlineReady=inline&&(kind==='energy'||(kind==='pro'?inline.pro_status==='READY':inline.ai_v3_status==='READY'));
     const local=inlineReady?(kind==='ai'?inline.ai_v3.map(r=>r.day):inline[kind]).filter(d=>dates.has(d)).length:null;
     const n=Array.isArray(rows)?rows.filter(r=>dates.has(r.day)).length:local;
     el.textContent=(daily?'구간 '+(n===null?'미확인':n+'건'):'완료 일봉 전용')+' / 전체 '+(Array.isArray(rows)?rows.length+'건':'미확인')+(enabled(toggle)?'':' · 숨김');
   }
   const nav=signalNavigation(x,start,end),label=byId('signalExploreStatus');
   if(label)label.textContent=nav.records==null?'전체 선정 기록 미조회 · 새로 조회하세요':!nav.records.length?'이 종목의 해당 연구 선정 기록 없음':'최근 선정일 '+nav.latest.replace(/^(\d{4})(\d{2})(\d{2})$/,'$1-$2-$3')+' · 과거 연구 전용';
   const summary=byId('terminalNotice');
   if(summary && !['5분','15분'].includes(timeframe)){
     const note=nav.records==null?'신호 기록 조회 전 · 차트 도구에서 다시 조회할 수 있습니다.':nav.records.length?'':'선택한 유형의 과거 연구 신호가 없습니다.';
     const message=[historical?.signalNotice,note].filter(Boolean).join(' · ');
     if(summary.textContent!==message)summary.textContent=message;
   }
   for(const [id,k] of [['signalLatest','latest'],['signalPrevious','previous'],['signalNext','next']]){const el=byId(id);if(el)el.disabled=!nav[k]||!nav.symbol;}
 }
 function navigateSignal(direction){
   if(!current)return;
   if(current?.publicExample){
     const anchor=hovered ?? exampleMarker ?? current.chart.dates.length;
     const target=direction==='previous'?exampleEvents.findLast(i=>i<anchor):direction==='next'?exampleEvents.find(i=>i>anchor):exampleEvents.at(-1);
     if(target!=null){
       hovered=exampleMarker=target;
       offset=clamp(current.chart.dates.length-1-target-Math.floor(visible/2),0,Math.max(0,current.chart.dates.length-visible));
       render();
     }
     return;
   }
   const {x,start,end}=range(),n=signalNavigation(x,start,end),d=n[direction];
   if(d)void jumpDate(d.replace(/^(\d{4})(\d{2})(\d{2})$/,'$1-$2-$3'),n.symbol,false);
 }
 function render(){
   // The existing render pipeline reads current. Temporarily substitute the
   // private display copy only during synchronous drawing, then restore KIS.
   const original=current;
   if(kiwoomView&&kiwoomContext()&&Date.now()-kiwoomFreshAt<=8000&&(chartDate(current.chart.dates.at(-1))<chartDate(kiwoomView.chart.dates.at(-1))||current.chart.partial?.at(-1)))current=kiwoomView;
   try{renderChart();}finally{current=original;}
 }
 function renderChart(){
   syncChartFlowLink();
   showChartProExplanation();
   const canvas=byId('candleCanvas');if(!canvas||!current||!valid(current)||canvas.clientWidth<60)return;
   const light = document.documentElement?.dataset?.theme === 'light';
   const device=Math.min(window.devicePixelRatio||1,2.5),width=canvas.clientWidth,height=canvas.clientHeight||315;
   canvas.width=Math.round(width*device);canvas.height=Math.round(height*device);
   const ctx=canvas.getContext('2d');ctx.setTransform(device,0,0,device,0,0);ctx.clearRect(0,0,width,height);
   const {x,start,end,cnt}=range(),left=10,right=64,top=24,bottom=27,volHeight=52,sep=historical?54:ppsDailyKey(x)&&byId('ppsChartOverlay')?.checked?25:11;
   if(!historical&&!current.kiwoom_display_only)requestDailyPps(x);
   const cw=width-left-right,pBottom=height-bottom-volHeight-sep,pHeight=pBottom-top;
   if(cw<=20||pHeight<=30||cnt===0)return;
   canvas.dataset.windowStart=x.dates[start];canvas.dataset.windowEnd=x.dates[end-1];canvas.dataset.windowCount=String(cnt);
   const indicator=byId('chartWindowCount');if(indicator)indicator.textContent=cnt+' / '+x.dates.length+'봉'+(signalChart()?' · 오른쪽: 과거 / 왼쪽: 최근':'');
   const ma=[...(x.ema20||[]).slice(start,end),...(x.ema50||[]).slice(start,end)].filter(v=>Number.isFinite(v));
   const lo=Math.min(...x.low.slice(start,end),...ma),hi=Math.max(...x.high.slice(start,end),...ma),pad=Math.max((hi-lo)*.12,hi*.0001);
   const min=lo-pad,max=hi+pad,y=v=>top+(max-v)/(max-min)*pHeight;
   const bx=i=>left+((i-start)+.5)*cw/cnt,step=cw/cnt;
   ctx.font='11px system-ui, sans-serif';ctx.textAlign='right';ctx.textBaseline='middle';
   for(let i=0;i<4;i++){
     const yy=top+i*pHeight/3;ctx.strokeStyle=(light?'#dddde2':'#343435');ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(width-right+3,yy);ctx.stroke();ctx.fillStyle=(light?'#5a5e6b':'#b5b4b5');ctx.fillText(fmt(max-i*(max-min)/3),width-4,yy);
   }
   const maxVol=Math.max(1,...x.volume.slice(start,end)),vy=height-bottom;
   for(let i=start;i<end;i++){
     const open=x.open[i],close=x.close[i],high=x.high[i],low=x.low[i],up=close>=open,xx=bx(i),color=up?(light?'#c72d46':'#ff7886'):(light?'#165ace':'#75b1ff'),partial=!!x.partial?.[i],displayOnly=!!x.display_only?.[i];
     const bodyWidth=Math.max(2,Math.min(18,step*.68));
     ctx.globalAlpha=(partial||displayOnly)?.60:1;
     if(mode==='candles'){
       ctx.strokeStyle=color;ctx.lineWidth=1.2;if(partial)ctx.setLineDash([2,3]);
       ctx.beginPath();ctx.moveTo(xx,y(high));ctx.lineTo(xx,y(low));ctx.stroke();ctx.setLineDash([]);
       ctx.fillStyle=color;
       const yy=Math.min(y(open),y(close)),hh=Math.max(1.5,Math.abs(y(open)-y(close)));
       ctx.fillRect(xx-bodyWidth/2,yy,bodyWidth,hh);
       if(partial||displayOnly){ctx.strokeStyle=displayOnly?'#e8bc71':'#d9f2ed';ctx.setLineDash([2,3]);ctx.strokeRect(xx-bodyWidth/2,yy,bodyWidth,hh);ctx.setLineDash([]);}
     }
     ctx.fillStyle=up?'#b35157':'#4e80b4';
     const h=Number(x.volume[i])/maxVol*volHeight,vwidth=Math.max(1.5,Math.min(16,step*.56));
     ctx.fillRect(xx-vwidth/2,vy-h,vwidth,h);
     ctx.globalAlpha=1;
   }
   const drawLine=(vals,color,lineWidth)=>{
     ctx.strokeStyle=color;ctx.lineWidth=lineWidth;ctx.lineJoin='round';ctx.beginPath();let started=false;
     for(let i=start;i<end;i++){const v=vals?.[i];if(v==null||!Number.isFinite(v)){started=false;continue;}
       const xx=bx(i);if(started)ctx.lineTo(xx,y(v));else{ctx.moveTo(xx,y(v));started=true;}}
     ctx.stroke();
   };
   if(mode==='line')drawLine(x.close,'#ffc16e',2.4);
   drawLine(x.ema20,'#9eb8ff',1.4);drawLine(x.ema50,'#e8bc71',1.4);
   // Only annotate exact matching completed daily OHLCV. Never project onto W/M/Y or partial bars.
   if(researchReady()&&byId('candleResearchOverlay')?.checked){
     for(let i=start;i<end;i++){
       const r=matchedResearch(x,i);if(!r)continue;
       const xx=bx(i),above=clamp(y(x.high[i])-10,top+5,pBottom-7),below=clamp(y(x.low[i])+11,top+6,pBottom-6);
       if((r.baseline==='BUY'&&enabled('legacyBuyOverlay'))||(r.baseline==='SELL'&&enabled('legacySellOverlay'))){
         const buy=r.baseline==='BUY';ctx.beginPath();ctx.arc(xx,buy?below:above,3.6,0,Math.PI*2);
         ctx.fillStyle=buy?(light?'#855100':'#ffc566'):'#ff8790';ctx.fill();ctx.strokeStyle='#061b27';ctx.lineWidth=1.2;ctx.stroke();
       }
       if(r.five_core==='BUY'&&enabled('fiveCoreOverlay')){
         ctx.beginPath();ctx.arc(xx,clamp(above-8,top+4,pBottom-7),3.1,0,Math.PI*2);
         ctx.fillStyle='#8ab4ff';ctx.fill();ctx.strokeStyle='#061b27';ctx.lineWidth=1;ctx.stroke();
       }
     }
   }

   let atrMarks=0,atrDates=0;
   for(let i=start;i<end;i++){
     const r=atrResearchAt(x,i);if(!r){
       // Date-only event on separate timeline, never anchored to a mismatched price.
       if(atrResearchAt(x,i,true)){atrDates++;const xx=bx(i),yy=pBottom+7;ctx.beginPath();ctx.moveTo(xx,yy-3);ctx.lineTo(xx+3,yy);ctx.lineTo(xx,yy+3);ctx.lineTo(xx-3,yy);ctx.closePath();ctx.strokeStyle='#d9a2ff';ctx.lineWidth=1.5;ctx.stroke();}continue;
     }
     atrMarks++;
     const xx=bx(i),yy=clamp(y(x.low[i])+22,top+7,pBottom-7);
     ctx.beginPath();ctx.moveTo(xx,yy-4);ctx.lineTo(xx+4,yy);ctx.lineTo(xx,yy+4);ctx.lineTo(xx-4,yy);ctx.closePath();ctx.fillStyle='#d9a2ff';ctx.fill();ctx.strokeStyle='#061b27';ctx.lineWidth=1;ctx.stroke();
   }
   let energySetups=0,energyDates=0,proDates=0,aiDates=0;
   for(let i=start;i<end;i++){
     const e=energyAt(x,i),xx=bx(i);
     if(e.setup){
       energySetups++;
       const yy=clamp(y(x.low[i])+33,top+7,pBottom-7);
       ctx.beginPath();ctx.moveTo(xx,yy-5);ctx.lineTo(xx+5,yy+4);ctx.lineTo(xx-5,yy+4);ctx.closePath();ctx.fillStyle='#ffc36e';ctx.fill();ctx.strokeStyle='#061b27';ctx.lineWidth=1;ctx.stroke();
     }
     if(e.selected||e.pro||e.ai){
       if(e.selected)energyDates++;
       // Date strip above plot: never represents a price level.
       if(e.pro)proDates++;
       if(e.ai)aiDates++;
       if(historical){
         const ey=pBottom+18;
         if(e.selected){ctx.strokeStyle='#ffc36e';ctx.lineWidth=1.2;ctx.beginPath();ctx.moveTo(xx,ey-4);ctx.lineTo(xx-4,ey+3);ctx.lineTo(xx+4,ey+3);ctx.closePath();ctx.stroke();}
         if(e.pro){const py=pBottom+30;ctx.strokeStyle='#ff738c';ctx.beginPath();for(let j=0;j<10;j++){const a=-Math.PI/2+j*Math.PI/5,r=j%2?2:4.8;const px=xx+Math.cos(a)*r,qy=py+Math.sin(a)*r;if(j===0)ctx.moveTo(px,qy);else ctx.lineTo(px,qy);}ctx.closePath();ctx.stroke();}
         if(e.ai){ctx.fillStyle='#ffe28a';ctx.strokeStyle='#ffe28a';ctx.lineWidth=1.3;ctx.beginPath();ctx.arc(xx,pBottom+40,3,0,Math.PI*2);if(e.ai==='LEARNED_FILTER')ctx.fill();else ctx.stroke();}
       }else{
         if(e.ai){ctx.strokeStyle='#ffe28a';ctx.fillStyle='#ffe28a';ctx.beginPath();ctx.arc(xx,top-17,3.5,0,Math.PI*2);if(e.ai==='LEARNED_FILTER')ctx.fill();else ctx.stroke();}
         if(e.selected||e.pro){ctx.fillStyle=e.pro?'#ff738c':'#ffc36e';ctx.fillRect(xx-3,top-12,6,7);}
         ctx.beginPath();ctx.moveTo(xx,top+1);ctx.lineTo(xx-4,top-5);ctx.lineTo(xx+4,top-5);ctx.closePath();ctx.fill();
       }
     }
   }
   if(historical){
     ctx.font='10px system-ui';ctx.textAlign='left';
     for(const [dy,color,label] of [[7,'#d9a2ff','◇ ATR'],[18,'#ffc36e','△ 에너지'],[30,'#ff738c','☆ PRO']]){
       ctx.strokeStyle='rgba(140,185,195,.13)';ctx.beginPath();ctx.moveTo(left,pBottom+dy);ctx.lineTo(width-right,pBottom+dy);ctx.stroke();
       ctx.fillStyle=color;ctx.fillText(label,width-right+3,pBottom+dy);
     }
   }
   let ppsMarks=0,ppsCovered=0;
   const ppsStatus=byId('ppsChartStatus'),ppsEnabled=byId('ppsChartOverlay')?.checked;
   const ppsData=historical?historical.pps:dailyPps(x),ppsEligible=historical||ppsDailyKey(x);
   if(ppsEligible&&ppsEnabled){
     const covered=new Set(ppsData?.covered_days||[]);
     for(let i=start;i<end;i++){
       if(!x.partial?.[i]&&!x.display_only?.[i]&&covered.has(chartDate(x.dates[i]).replace(/-/g,'')))ppsCovered++;
       if(!ppsAt(x,i))continue;
       ppsMarks++;const xx=bx(i),yy=pBottom+(historical?48:19);
       ctx.fillStyle=(light?'#855100':'#ffc566');ctx.fillRect(xx-2.5,yy-2.5,5,5);
     }
     ctx.font='10px system-ui';ctx.textAlign='left';ctx.fillStyle=(light?'#855100':'#ffc566');ctx.fillText('■ PPS',width-right+3,pBottom+(historical?48:19));
   }
   if(ppsStatus)ppsStatus.textContent=!ppsEnabled?'PPS 표시 꺼짐':!ppsEligible?'PPS는 완료 일봉 연구 전용':!historical&&ppsPending?.key===ppsDailyKey(x)?.key?'PPS 연구 기록 조회 중':!ppsCovered?'PPS 연구 기록 미확인 · 0건으로 해석 금지':('PPS 날짜 신호 '+ppsMarks+'건 · 검증 기록 '+ppsCovered+'/'+cnt+'봉 · 가격 미대조 · 실전 미반영'+(ppsCovered<cnt?' · 일부 날짜 미확인':''));
   updateSignalExplorer(x,start,end);
   const energyStatus=byId('energyChartStatus');
   if(energyStatus)energyStatus.textContent='과거 선정일 · 가격 미대조 · 실전 주문 아님'+(energySetups?' · 개별 조건 '+energySetups+'봉':'');
   const legacyStatus=byId('candleChartSignalStatus');
   if(legacyStatus){
     const s=signalChartSummary(x,start,end);
     legacyStatus.textContent=historical?.replay&&byId('candleChartOverlay')?.checked?`KRX 규칙 재계산 ${s.matched}/${cnt}봉 · 표시 선택 신호 ${s.marks}봉 · 5-Core 확인 ${getResearchRows().filter(r=>r.five_core_status==='READY'&&x.dates.slice(start,end).includes(r.date)).length}봉 · 실제 발송 기록 아님`:!byId('candleChartOverlay')?.checked?'기존 선택 신호 표시 꺼짐':base?.mode!=='스윙'||!['analysis','1d'].includes(timeframe)?'기존 신호는 스윙 완료 일봉 전용':!getResearchRows().length?'기존 신호 자료 없음 · '+(base?.candle_research?.reason||'스윙 분석을 다시 실행하세요'):s.marks>0?'현재 화면 기존 신호 '+s.marks+'개 봉 · 일치 완료봉 '+s.matched+'개':s.inRange>0?'현재 구간 신호 '+s.inRange+'개 봉 · OHLCV 불일치/미확정 · 아래 분석 일봉 버튼 이용':s.total>0?'현재 구간 신호 없음 · 분석 전체 신호 '+s.total+'개 봉 · 축소 또는 과거 이동':'표시 선택된 방향 신호 0개 봉';
   }
   const atrStatus=byId('atrChartStatus');
   if(atrStatus&&historical?.atrDates!==null&&historical?.atrDates!==undefined){atrStatus.textContent=!byId('atrChartOverlay')?.checked?'저변동성 표시 꺼짐':`Neon 자동 조회 · 날짜 선정 ${atrDates}건 / 가격 일치 ${atrMarks}건 · 파일 불필요 (날짜 표시는 가격 미대조)`;}
   else if(atrStatus&&window.NOVAATRResearch?.loaded()){
     const count=window.NOVAATRResearch?.summary?.(historical?.symbol||base?.symbol,x,start,end);
     atrStatus.textContent=!byId('atrChartOverlay')?.checked?'저변동성 표시 꺼짐':!(timeframe==='1d'||(timeframe==='analysis'&&base.mode==='스윙'))?'저변동성은 완료 일봉 전용':!count?'연구 파일 확인 · 현재 표시 '+atrMarks+'건':count.total===0?'선택 종목은 연구 기간 최종 선정 기록 0건':count.inRange===0?'선택 종목 전체 '+count.total+'건 · 현재 차트 범위 내 0건':count.withBar===0?'차트용 OHLCV가 없는 파일 · 차트 전용 JSON을 선택하세요':'선택 종목 전체 '+count.total+'건 · 현재 날짜 '+count.inRange+'건 · 가격 일치 '+atrMarks+'건 · 날짜만 '+atrDates+'건(가격 불일치) · 미표시 '+(count.inRange-atrMarks-atrDates)+'건';
   }
   [['long_stop_reference','#ee7a8a','손절'],['long_target_reference',(light?'#855100':'#ffc566'),'목표']].forEach(([k,color,label])=>{
     const v=current[k];if(!enabled('riskChartOverlay')||!Number.isFinite(v)||v<min||v>max)return;
     ctx.setLineDash([4,5]);ctx.strokeStyle=color;ctx.beginPath();ctx.moveTo(left,y(v));ctx.lineTo(width-right,y(v));ctx.stroke();ctx.setLineDash([]);
     ctx.fillStyle=color;ctx.font='10px system-ui';ctx.textAlign='left';ctx.fillText(label,left+4,y(v)-7);ctx.textAlign='right';
   });
   // Structure+ATR references are visible only for the analysis candle period.
   // They are distinct from the legacy ATR lines and never authorize orders.
   if(enabled('riskChartOverlay')&&timeframe==='analysis' && current.risk_structure){
     [['stop','#ffb85f','구조 손절'],['target','#9ee0ff','구조 목표']].forEach(([key,color,label])=>{
       const v=current.risk_structure[key],old=current[key==='stop'?'long_stop_reference':'long_target_reference'];
       if(!Number.isFinite(v)||v<min||v>max||Math.abs(v-old)<(max-min)*.003)return;
       ctx.setLineDash([2,4]);ctx.strokeStyle=color;ctx.lineWidth=1.4;ctx.beginPath();ctx.moveTo(left,y(v));ctx.lineTo(width-right,y(v));ctx.stroke();ctx.setLineDash([]);
       ctx.fillStyle=color;ctx.font='10px system-ui';ctx.textAlign='left';ctx.fillText(label,left+4,y(v)+10);
     });
   }
   ctx.fillStyle=(light?'#5a5e6b':'#adabac');ctx.textAlign='left';ctx.font='10px system-ui';ctx.fillText('거래량',left+4,vy-volHeight+8);
   [start,Math.floor((start+end-1)/2),end-1].forEach((i,j)=>{if(i<start||i>=end)return;
     ctx.textAlign=j===0?'left':j===2?'right':'center';ctx.fillText(periodStamp(x.dates[i]),bx(i),height-10);});
   if(historical){const i=x.dates.indexOf(historical.day);if(i>=start&&i<end){const xx=bx(i);ctx.strokeStyle='#f5d47f';ctx.setLineDash([4,3]);ctx.beginPath();ctx.moveTo(xx,top);ctx.lineTo(xx,vy);ctx.stroke();ctx.setLineDash([]);ctx.fillStyle='#f5d47f';ctx.textAlign='center';ctx.fillText('기준일',clamp(xx,left+20,width-right-20),top+9);}}
   if(hovered!=null&&hovered>=start&&hovered<end){const xx=bx(hovered);
     ctx.strokeStyle='#edb567';ctx.setLineDash([3,3]);ctx.beginPath();ctx.moveTo(xx,top);ctx.lineTo(xx,vy);ctx.stroke();ctx.setLineDash([]);}
   if(current?.publicExample && exampleMarker!=null && exampleMarker>=start && exampleMarker<end){
     const xx=bx(exampleMarker), yy=vy-x.volume[exampleMarker]/maxVol*volHeight;
     ctx.strokeStyle='#f7b751';ctx.setLineDash([4,4]);ctx.beginPath();ctx.moveTo(xx,top);ctx.lineTo(xx,yy);ctx.stroke();ctx.setLineDash([]);
     ctx.fillStyle='#f7b751';ctx.beginPath();ctx.arc(xx,yy,2.8,0,Math.PI*2);ctx.fill();
     const tx=clamp(xx+7,left+4,width-right-64);
     ctx.fillStyle='#181716';ctx.fillRect(tx-3,yy-22,61,16);
     ctx.font='11px system-ui';ctx.fillStyle='#ffd08a';ctx.textAlign='left';ctx.fillText('거래량 증가',tx,yy-14);
   }
   const displayIndex=historical?x.dates.indexOf(historical.day):-1;
   const readoutIndex=hovered!=null && hovered>=start && hovered<end?hovered:displayIndex>=0?displayIndex:x.dates.length-1;
   window.NOVATerminal?.present(current,timeframe,readoutIndex,Boolean(historical));
   if(current.kiwoom_display_only&&readoutIndex===x.dates.length-1&&byId('terminalSource'))byId('terminalSource').textContent='키움 KRX · 미완성 봉';
   showChartProExplanation(chartProExplanation(x,readoutIndex,start,end));
   const endIndex=hovered!=null&&hovered<end&&hovered>=start?hovered:end-1;
   const unverified=current.display_current_daily?.status==='UNVERIFIED_COMPLETED'&&chartDate(x.dates[endIndex])===current.display_current_daily.date;
   const incomplete=(unverified?' · KIS 원본 일봉(정규장 미검증)':x.partial?.[endIndex]?' · 미완성 봉(현재 기간)':'')+(x.display_only?.[endIndex]?' · 차트 전용 / 분석 미반영':'');
   const indicators=(x.ema20?.[endIndex]==null?' · EMA20 자료 부족':'')+(x.ema50?.[endIndex]==null?' · EMA50 자료 부족':'');
   const historicalSignal=matchedResearch(x,endIndex);
   const signalNote=historicalSignal&&byId('candleResearchOverlay')?.checked?' · 과거 13역할 '+({BUY:'매수',SELL:'매도',HOLD:'관망'}[historicalSignal.baseline]||'미확인')+' / 5-Core '+({BUY:'매수',SELL:'매도',HOLD:'관망'}[historicalSignal.five_core]||'미확인')+' (재구성 연구)':'';
   byId('candleDetails').textContent=`${periodStamp(x.dates[endIndex],true)}${incomplete} · 시 ${fmt(x.open[endIndex])} / 고 ${fmt(x.high[endIndex])} / 저 ${fmt(x.low[endIndex])} / 종 ${fmt(x.close[endIndex])} · 거래량 ${fmt(x.volume[endIndex])}${indicators}${signalNote}${atrResearchAt(x,endIndex)?' · 저변동성 선검사 연구 후보 (실전 미반영)':atrResearchAt(x,endIndex,true)?' · KRX 저변동성 연구 날짜 (가격 미대조·실전 미반영)':''}`;
   const energy=energyAt(x,endIndex);
   if(historical&&!historical.signals&&!window.NOVAEnergyHistory?.loaded?.())byId('candleDetails').textContent+=' · 연구 신호 조회 미확인';
   if(energy.setup||energy.selected||energy.pro||energy.ai)byId('candleDetails').textContent+=(energy.setup?' · 상승에너지 종목별 연구 조건 충족(순위 미검증)':'')+(energy.selected?' · Neon 과거 선정일(가격 미대조)':'')+(energy.pro?' · PRO 과거 연구(실전 미반영)':'')+(energy.ai?' · AI PRO v3 과거 '+(energy.ai==='LEARNED_FILTER'?'ML 필터 통과':'기존 전략 유지')+'(실전 미반영)':'');
   const pps=ppsAt(x,endIndex);
   if(pps){const f=pps.features;const cls=pps.lanes.includes('atr')?'A · 우선 검증군':'B · 탐색군';byId('candleDetails').textContent+=' · PPS '+cls+' (연구 등급)';byId('candleDetails').textContent+=' · '+pps.lanes.map(k=>PPS_LABELS[k]).join(' / ')+' · 120일 위치 '+(100*f.p120).toFixed(2)+'% · 20일 위치 '+(100*f.p20).toFixed(2)+'% · 상대강도 '+(100*f.peer_rs).toFixed(2)+'% · 연구 날짜 표시(가격 미대조)';}
   showResearch(x.display_only?.[endIndex]?null:chartDate(x.dates[endIndex]));
 }
 function setCurrent(data){
   window.NOVAChartPreview?.close();
   current=valid(data)?data:null;syncChartFlowLink();hovered=null;offset=0;visible=byId('candleCanvas')?.clientWidth<600?38:65;
   exampleEvents=current?.publicExample?window.NOVATerminal.volumeEvents(current.chart):[];
   exampleMarker=exampleEvents.find(i=>i>=current.chart.dates.length-Math.floor(visible*.65)) ?? exampleEvents.at(-1) ?? null;
   resetResearch();
   if(!current){blank('OHLC 데이터가 없거나 유효하지 않아 차트를 표시하지 않습니다.');return;}
   const last=current.chart.dates[current.chart.dates.length-1];
   if(byId('chartEnd'))byId('chartEnd').textContent=
      `${timeframe==='analysis'?'분석봉':timeframeLabel[timeframe]} · ${periodStamp(last)}`;
   requestAnimationFrame(render);
 }
 async function selectPeriod(force=false,preferSignals=false){
   if(historical||datePending){leaveDateMode();dateStatus('최신 차트로 돌아갑니다.');}
   stopLive();
   if(request){request.abort();request=null;}
   const id=++serial;
   if(!force){lastSessionPhase=null;analysisPhase=null;}
   if(byId('terminalNotice'))byId('terminalNotice').textContent='';
   if(!base){blank('최신 차트를 보려면 종목을 분석하세요.');return;}
   window.NOVATerminal?.periods(timeframe==='analysis'?(base.mode==='스윙'?'1d':base.mode):timeframe);
   if(base.publicExample){
     const period=timeframe==='analysis'?'1d':timeframe;
     try{
       const data=await window.NOVATerminal.example(period);
       if(id!==serial)return;
       setCurrent(data);
       byId('candleDateJump').value=base.chart.dates.at(-1);
       dateStatus('예시 일봉 범위 '+base.chart.dates[0]+' ~ '+base.chart.dates.at(-1));
       liveStatus('고정된 예시 데이터 · 가상 시계열');
       setStatus(timeframeLabel[period]+' · 가상 종목');
       byId('terminalNotice').textContent='예시 신호는 직전 10봉 평균보다 거래량이 45% 넘게 증가한 봉입니다.';
     }catch(e){if(id===serial)blank(e.message);}
     return;
   }
   if(timeframe==='5분'||timeframe==='15분'){
     await selectMinutePeriod(id);
     return;
   }
   if(timeframe==='analysis'){
     liveStatus('분석 완료봉 + KIS 차트 전용 추가 봉 · AI 판단은 변경하지 않음');
     setCurrent({...base,chart:Object.fromEntries(Object.entries(base.chart).map(([k,v])=>[k,Array.isArray(v)?v.slice():v])),chart_timeframe:'analysis'});
     startLive(id);
     const unit=base.mode==='스윙'?'일봉':base.mode+'봉';
     if(base.is_demo){setStatus(unit+' · 가상 분석 완료봉');return;}
     setStatus(`${unit} · 분석 완료봉 + 차트 전용 추가 봉(금색 점선) · 실제 판단은 기존 완료봉만 사용${base.daily_integrity?.session_reconstructed?' · 최신 정규장 일봉 재구성 / 이전 봉 세션 미검증':''}${base.daily_integrity?.signal_hold?' · 최신 봉 제외: '+base.daily_integrity.reason:''}`,base.daily_integrity?.signal_hold?'error':undefined);
     return;
   }
   const actualSource=chartHistorySource(base,provider);
   const key=`${actualSource}/${base.symbol}/${timeframe}`;
   let data;
   if(window.NOVA_PREVIEW_DATA){data=window.NOVA_PREVIEW_LONG_CHARTS?.[timeframe];
     if(!data){blank('오프라인 데모의 장기 가상자료가 없습니다.');setStatus('가상 장기 봉 자료 없음','error');return;}
   }else{
     const cached=recent.get(key);
     let showingCached=false;
     let previewLabel='';
     if(actualSource!=='kis'&&cached&&Date.now()-cached.time<3*60*1000)data=cached.data;
     else{
       // Same symbol/source/period only, in-memory and short-lived. Pending
       // charts are display-only until the server confirms fresh data.
       if(actualSource==='kis'&&cached&&Date.now()-cached.time>=0&&Date.now()-cached.time<180000&&valid(cached.data)){
         const old=cached.data.chart;
         const chart=Object.fromEntries(Object.entries(old).map(([k,v])=>[k,Array.isArray(v)?v.slice():v]));
         chart.display_only=chart.dates.map(()=>true);
         setCurrent({...base,chart,chart_timeframe:timeframe});
         showingCached=true;
         previewLabel='이전 조회 '+new Date(cached.time).toLocaleTimeString('ko-KR');
         liveStatus(previewLabel+' · 최신 확인 중','pending');
       }else if(!force&&initialDailyPreview(base,actualSource,timeframe)){
         setCurrent({...base,chart:initialDailyPreview(base,actualSource,timeframe),chart_timeframe:timeframe});
         showingCached=true;
         previewLabel='기존 분석봉 미리보기';
         liveStatus(previewLabel+' · 장기 일봉 조회 중 · 신호 표시 보류','pending');
       }else if(!force)blank(`${timeframeLabel[timeframe]} 과거 일봉을 조회해 합산 중…`);
       setStatus(`${timeframeLabel[timeframe]} 조회 중 · 신호는 변경되지 않습니다`,'loading');
       const ctrl=new AbortController();request=ctrl;
       const timeout=setTimeout(()=>ctrl.abort(),38000);
       try{
         const params=new URLSearchParams({symbol:base.symbol,source:actualSource,timeframe});
         const headers=getAuth();
         const response=await fetch('/api/chart/history?'+params,{headers,credentials:'same-origin',cache:'no-store',signal:ctrl.signal});
         if(!response.ok){const j=await response.json().catch(()=>({}));throw new Error(typeof j.detail==='string'?j.detail:`HTTP ${response.status}`);}
         data=await response.json();
         if(!valid(data))throw new Error('봉 배열에 누락되거나 비정상적인 가격이 있습니다.');
         if(serial!==id||ctrl.signal.aborted)return;
         recent.delete(key);recent.set(key,{time:Date.now(),data});while(recent.size>20)recent.delete(recent.keys().next().value);
       }catch(err){if(serial!==id)return;
         if(showingCached){
           setStatus(`${timeframeLabel[timeframe]} 이전 조회 봉 유지 · 최신 확인 실패`,'error');
           liveStatus('최신성 미확인 · '+previewLabel+' · 다시 주기를 선택해 조회하세요.','unavailable');return;
         }
         if(force&&current&&valid(current)){
           liveStatus('마감 봉 재조회 실패 · 마지막 조회 봉 유지 · 확정 여부 미확인','unavailable');
           lastSessionPhase='retry';scheduleLive(id,60000);return;
         }
         blank(`${timeframeLabel[timeframe]} 표시 불가 · ${err.name==='AbortError'?'조회 시간이 초과됐거나 취소됐습니다.':err.message}`);
         liveStatus(actualSource==='kis'?'KIS 차트 연결 실패 · 환경변수 KIS_APP_KEY / KIS_APP_SECRET 및 조회 권한을 확인하세요':'장중 봉 연결 해제 · 현재 선택한 공급원은 실시간 연동이 아닙니다','unavailable');
         setStatus(`${timeframeLabel[timeframe]} 데이터를 확인할 수 없습니다. 분석 주기 또는 시세 공급원을 변경하세요.`,'error');return;
       }finally{clearTimeout(timeout);if(request===ctrl)request=null;}
     }
   }
   if(serial!==id||!base)return;
   setCurrent({...base,display_current_daily:data.display_current_daily,last_completed_daily:data.last_completed_daily,chart:Object.fromEntries(Object.entries(data.chart).map(([k,v])=>[k,Array.isArray(v)?v.slice():v])),chart_timeframe:timeframe});
   if(preferSignals&&data.display_current_daily?.status!=='UNVERIFIED_COMPLETED'&&shouldUseAnalysisSignalChart(current.chart)){
     timeframe='analysis';const el=byId('candleTimeframe');if(el)el.value='analysis';
     await selectPeriod(false,false);
     const status=byId('candleStatus');if(status)status.textContent+=' · 신호 확인을 위해 분석 완료 일봉으로 전환 (가격차트와 분석 자료 불일치/범위 차이)';
     return;
   }
   startLive(id);
   setStatus(`${timeframeLabel[timeframe]} ${data.chart.dates.length}개 표시 / 전체 ${data.count??data.chart.dates.length}개 · ${chartDates(timeframe,data,base)}${data.display_current_daily?.status==='UNVERIFIED_COMPLETED'?' · 최신일 '+data.display_current_daily.date+' KIS 원본 미검증 봉(차트 전용, 신호 제외)':data.partial_last?' · 차트 전용 미완성 봉 포함':''}${data.display_current_daily?.status==='PROVISIONAL'?' · KIS 원본 당일 봉(정규장 확정 전)'+(data.display_current_daily.calendar_verified===false?' · 거래일 달력 미확인':''):''} · 신호 계산과 분리${data.kis_chart_preview?.state==='PREVIEW_ONLY'?` · KIS Preview(정식 MAX 아님) ${data.kis_chart_preview.day} / 1일 ${data.kis_chart_preview.metrics.return_1d_pct}% / 5일 ${data.kis_chart_preview.metrics.return_5d_pct}% / 20일 ${data.kis_chart_preview.metrics.return_20d_pct}% / 20일 고점대비 ${data.kis_chart_preview.metrics.prior_20d_high_distance_pct}% / 거래량 ${data.kis_chart_preview.metrics.native_volume_ratio_20d}배(원본 범위 미검증)`:data.kis_chart_preview?` · KIS Preview 보류: ${{CLOCK_UNKNOWN:'조회 시각 미확인',LATEST_SESSION_UNAVAILABLE:'최신 거래일 자료 부족',SETTLEMENT_PENDING:'정규장 검증 대기',LATEST_KIS_INTEGRITY_HOLD:'최신 일봉 검증 보류',REGULAR_REFERENCE_UNAVAILABLE:'정규장 비교 자료 부족',INSUFFICIENT_HISTORY:'21거래일 자료 부족',HISTORY_GAP_OR_DUPLICATE:'일봉 누락 또는 중복',INVALID_BAR:'비정상 일봉',NATIVE_REGULAR_PRICE_MISMATCH:'원본과 정규장 가격 불일치',INVALID_METRICS:'비정상 계산값',PREVIEW_UNAVAILABLE:'검증 실패'}[data.kis_chart_preview.reason]||'확인 필요'}`:''}${data.daily_integrity?.session_reconstructed?' · 최신 정규장 일봉 재구성 / 이전 봉 세션 미검증':''}${data.daily_integrity?.signal_hold?' · '+(data.daily_integrity.rejected_date||'최신')+' 차트 원본 검증 보류 · '+(data.daily_integrity.reason||'검증 보류'):''}`,data.daily_integrity?.signal_hold?'error':undefined);
 }
 function changeTimeframe(period){
   if(!periods.has(period)||(!base&&!awaitingAnalysis))return;
   timeframe=period;
   const tf=byId('candleTimeframe');if(tf)tf.value=period;
   if(!base?.publicExample){try{localStorage.setItem('nova4-chart-timeframe',period);}catch{}}
   if(!base){
     // No data yet. The next valid draw will issue the only chart request.
     window.NOVATerminal?.periods(period);
     const notice=byId('terminalNotice');
     if(notice)notice.textContent='시세 조회 중 · '+timeframeLabel[period]+' 선택';
     return;
   }
   void selectPeriod();
 }
 // Minute shortcuts load a read-only chart. The decision engine retains its selected mode.
 let manualMinuteRetryAt=0;
 async function selectMinutePeriod(id){
   const period=timeframe,symbol=base.symbol;
   if(base.is_demo===false&&base.mode!==period&&Date.now()<manualMinuteRetryAt){blank('분봉 요청 제한 · '+Math.ceil((manualMinuteRetryAt-Date.now())/1000)+'초 후 같은 주기를 다시 선택하세요.');return;}
   blank(period+'봉 조회 중…');
   const ctrl=new AbortController();request=ctrl;
   const timer=setTimeout(()=>ctrl.abort(),38000);
   try{
     let data,historyMeta=null;
     if(base.mode===period){data=base;}
     else if(window.NOVA_PREVIEW_DATA){data=window.NOVA_PREVIEW_DATA[period];}
     else{
       const demo=base.is_demo===true;
       const params=new URLSearchParams({symbol,mode:period});
       if(demo)params.set('source','demo');else params.set('history','true');
       const response=await fetch((demo?'/api/analysis?':'/api/chart/analysis-live?')+params,
         {headers:getAuth(),credentials:'same-origin',cache:'no-store',signal:ctrl.signal});
       if(response.status===429){
         const retry=Number(response.headers?.get('Retry-After'));
         const seconds=Number.isFinite(retry)&&retry>0?Math.max(1,Math.ceil(retry)):60;
         if(!demo)manualMinuteRetryAt=Math.max(manualMinuteRetryAt,Date.now()+seconds*1000);
         throw Error('분봉 요청 제한 (HTTP 429) · '+seconds+'초 후 같은 주기를 다시 선택하세요.');
       }
       if(!response.ok)throw Error('시세 조회 실패 (HTTP '+response.status+')');
       const result=await response.json();
       if(result.symbol!==symbol||result.mode!==period)throw Error('종목 또는 주기 불일치');
       if(demo){if(result.is_demo!==true)throw Error('가상 시세 확인 실패');data=result;}
       else{
         if(result.display_only!==true||!Array.isArray(result.rows))throw Error('차트 전용 응답 확인 실패');
         const rows=result.rows;historyMeta=result;
         const chart={dates:rows.map(row=>row.date),partial:rows.map(row=>row.partial===true),display_only:rows.map(()=>true)};
         for(const key of ['open','high','low','close','volume'])chart[key]=rows.map(row=>row.bar[key]);
         data={symbol,mode:period,is_demo:false,chart};
       }
     }
     if(id!==serial)return;
     if(!valid(data))throw Error(historyMeta?.session_day?historyMeta.session_day+' 분봉 자료 부족 · KIS 조회 '+(historyMeta.history_status||'미확인'):'최근 거래일 분봉 자료 부족 · 거래일 또는 공급원 응답 미확인');
     setCurrent({symbol,mode:period,is_demo:base.is_demo,source:base.source,chart:data.chart,chart_timeframe:period});
     const session=historyMeta?.session_day?historyMeta.session_day+(historyMeta.previous_session?' · 직전 거래일':' · 당일'):'';
     const coverage=historyMeta?.history_status&&historyMeta.history_status!=='REACHED_OPEN'?' · 조회 범위 제한: '+historyMeta.history_status:'';
     setStatus(period+'봉 · 차트 전용 조회'+(session?' · '+session:'')+coverage);liveStatus('조회 시점 기준 · 분석 판단과 분리');
     if(byId('terminalNotice'))byId('terminalNotice').textContent=period+'봉 '+(session||'조회 시점 기준')+coverage+' · 같은 주기를 다시 누르면 갱신합니다.';
   }catch(e){if(id===serial)blank(e.name==='AbortError'?'분봉 조회 시간이 초과되었습니다.':e.message);}
   finally{clearTimeout(timer);if(request===ctrl)request=null;}
 }
 function clearTerminal(message,title,{loading=false}={}){
   awaitingAnalysis=loading;
   if(loading)install();
   stopLive();if(request){request.abort();request=null;}serial++;
   if(historical||datePending)leaveDateMode();
   base=null;document.body.classList.remove('terminal-example');
   if(restorePeriod!==null){timeframe=restorePeriod;restorePeriod=null;}
   const tf=byId('candleTimeframe');if(tf)tf.value=timeframe;
   const day=byId('candleDateJump');if(day){day.min='2023-11-27';day.removeAttribute('max');day.value='';}
   blank(message);window.NOVATerminal?.clear(message,title);
 }
 async function showExample(){
   awaitingAnalysis=false;install();
   const id=++serial;
   try{
     const data=await window.NOVATerminal.example('1d');
     if(id!==serial)return;
     restorePeriod=timeframe;timeframe='1d';byId('candleTimeframe').value='1d';
     document.body.classList.add('terminal-example');
     const day=byId('candleDateJump');day.min=data.chart.dates[0];day.max=data.chart.dates.at(-1);day.value=day.max;
     draw(data);
   }catch(e){if(id===serial)blank('예시 차트를 불러오지 못했습니다. 종목 검색에서 다시 시작하세요.');}
 }
 function draw(data){awaitingAnalysis=false;install();if(historical||datePending)leaveDateMode();byId('chartViewport')?.classList.remove('chart-expanded');const exp=byId('chartExpand');if(exp){exp.textContent='차트 크게 보기';exp.setAttribute('aria-expanded','false');}base=valid(data)?data:null;
   if(base&&!base.publicExample){
     document.body.classList.remove('terminal-example');
     const notice=byId('terminalNotice');if(notice)notice.textContent='';
   }
   const providerSelect=byId('candleProvider');
   if(providerSelect){
     providerSelect.disabled=base?.is_demo===true;
     providerSelect.value=providerSelect.disabled?'analysis':provider;
   }
   if(!base){stopLive();if(request)request.abort();serial++;blank('분석 시세가 없어서 차트를 표시하지 않습니다.');setStatus('차트 자료 없음','error');return;}
   selectPeriod(false,true);
   if(base.is_demo===false)void window.NOVAEnergyHistory?.load?.();
 }
 window.NOVACandles={draw,render,valid,selectPeriod};
 Object.assign(window.NOVACandles,{changeTimeframe,showExample,clearTerminal});
 window.NOVACandles.jumpDate=jumpDate;
})();
