/* Manual, independent, read-only research search. */
'use strict';
(()=>{
 const $=id=>document.getElementById(id);
 const labels={atr:'저변동성',energy:'상승에너지',pro:'상승에너지 PRO',ai:'AI PRO v3',pps_atr:'ATR + PPS',pps_energy:'ENERGY + PPS',pps_pro:'ENERGY PRO + PPS',pps_core:'5-Core 연구 범위 + PPS'};
 let active=null,previewActive=null,revision=0;
 function node(tag,text,cls){const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;}
 function selected(){return [...$('signalSearchKinds').querySelectorAll('input:checked')].map(e=>e.value);}
 function reset(msg='조건 변경 · 새 검색을 실행하세요.'){revision++;active?.abort();previewActive?.abort();active=null;previewActive=null;$('signalSearchResults').replaceChildren();$('signalSearchStatus').textContent=msg;$('signalSearchRun').disabled=!selected().length;$('signalSearchCancel').disabled=true;$('signalSearchRun').setAttribute('aria-busy','false');}
 async function run(){
   reset('확정 일봉과 선택 신호를 확인하고 있습니다…');const keys=selected();if(!keys.length)return;
   const rev=revision,controller=new AbortController();active=controller;
   $('signalSearchRun').disabled=true;$('signalSearchRun').setAttribute('aria-busy','true');$('signalSearchCancel').disabled=false;
   const timer=setTimeout(()=>controller.abort(),20000);
   try{
     if(window.NOVA_PREVIEW_DATA){$('signalSearchStatus').textContent='체험판에서는 실제 검색을 실행하지 않습니다.';return;}
     // Modern login uses an HttpOnly cookie, not a JavaScript-readable token.
     // The server is the sole authority for authentication, including legacy bearer login.
     const headers={};try{const token=sessionStorage.getItem('nova3-token');if(token)headers.Authorization='Bearer '+token;}catch{}
     const q=new URLSearchParams({signals:keys.join(','),mode:$('signalSearchMode').value,market:$('signalSearchMarket').value,day:$('signalSearchDay').value,lookback:$('signalSearchLookback').value});
     const r=await fetch('/api/research/signal-search?'+q,{headers,credentials:'same-origin',cache:'no-store',signal:controller.signal});
     if(rev!==revision)return;
     if(!r.ok){$('signalSearchStatus').textContent=r.status===401?'로그인 필요 또는 만료 · 상단 로그인 설정을 확인하세요.':r.status===409?'해당 기준일 또는 검증 자료를 사용할 수 없습니다.':r.status===429?'요청 제한 (429) · 조건을 유지했습니다. 잠시 후 직접 다시 검색하세요.':r.status===502?'시세 응답 오류 (502) · 신호 여부 미확인. 잠시 후 다시 검색하세요.':r.status>=500?'서버 또는 자료 공급원 응답 실패 · 신호 없음으로 판단하지 마세요.':'검색 자료 조회 실패';return;}
     const p=await r.json();if(rev!==revision)return;
     if(p.version!=='NOVA-SIGNAL-SEARCH-V1'||p.research_only!==true||p.orders_enabled!==false||!Array.isArray(p.rows)||!Array.isArray(p.days)||!Array.isArray(p.missing))throw Error('invalid');
     const box=$('signalSearchResults');
     if(!/^\d{8}$/.test(p.latest_published))throw Error('latest date');
     const iso=p.latest_published.replace(/^(\d{4})(\d{2})(\d{2})$/,'$1-$2-$3');
     const fmt=v=>typeof v==='string'&&/^\d{8}$/.test(v)?v.slice(0,4)+'-'+v.slice(4,6)+'-'+v.slice(6):'미확인';
     const completed=fmt(p.latest_completed);
     $('signalSearchDay').max=completed==='미확인'?iso:completed;
     const stored=fmt(p.latest_projection_day);
     $('signalSearchLatestInfo').textContent='최신 완료 거래일 '+completed+' / 연구 공개 허용일 '+iso+' / ATR·ENERGY·PRO 저장 최신일 '+stored+' · 전체시장 추천 기준일과 별도';
     if(typeof p.latest_completed==='string'&&p.latest_completed>p.latest_published){
       box.append(node('p','최신 완료 거래일 '+completed+'은 다음 거래일 오전 8시 이후 KRX 연구 공개 허용 대상입니다. 날짜 조회는 가능하지만 확정 신호는 수집·검증 전까지 미확인입니다.','note'));
     }
     if(p.status==='DATE_UNAVAILABLE'){
       $('signalSearchStatus').textContent='선택 기준일 또는 조회 기간을 사용할 수 없습니다. 최신 기준일 '+iso+' 또는 더 짧은 기간을 선택하세요.';
       return;
     }
     box.append(node('p','검색 요청 기준일 '+fmt(p.day)+' · '+p.days.length+'거래일 · 연구 전용','note'));
     const verified=Array.isArray(p.verified_days)?p.verified_days.filter(d=>/^\d{8}$/.test(d)):[];
     const usable=Array.isArray(p.usable_days)?p.usable_days.filter(d=>/^\d{8}$/.test(d)):[];
     box.append(node('p','선택 신호 전체 검증 최신일 '+(verified.length?fmt(verified[verified.length-1]):'없음')+' / 검색 가능 최신일 '+(usable.length?fmt(usable[usable.length-1]):'없음')+' (요청 기간 내)','note'));
     const previewAvailable=p.latest_price_preview_available_to_request===true&&p.day===p.latest_completed;
     const scope=Array.isArray(p.projection_scope)?p.projection_scope.find(x=>x.day===p.day):null;
     if(scope&&[scope.eligible,scope.scope,scope.stored_candidates].every(Number.isSafeInteger)){
       box.append(node('p','기준일 ATR·ENERGY·PRO 연구: 적격 '+scope.eligible+'종목 / 거래대금 상위 '+scope.scope+'종목 검토 / 저장 후보 '+scope.stored_candidates+'건 (전체시장 아님)','note'));
       const gate=p.market_gate_diagnostic;
       const row=gate?.state==='STORED_INDEX_METADATA_DIAGNOSTIC'&&Array.isArray(gate.days)?gate.days.find(x=>x.day===p.day):null;
       if(row&&row.markets){
         const reasons={INDEX_BELOW_MA20:'지수 ≤ 20일선',MA20_BELOW_MA50:'20일선 ≤ 50일선',NEGATIVE_RET20:'20일 수익률 음수',HIGH_VOL20:'20일 변동성 4% 초과'};
         for(const market of ['KOSPI','KOSDAQ']){
           if(p.market!=='all'&&p.market!==market.toLowerCase())continue;
           const g=row.markets[market];
           if(!g||typeof g.passed!=='boolean'||!Array.isArray(g.reasons)||!g.reasons.every(x=>Object.hasOwn(reasons,x)))continue;
           box.append(node('p',(market==='KOSPI'?'코스피':'코스닥')+' 전일 시장 필터: '+(g.passed?'통과':'차단 · '+g.reasons.map(x=>reasons[x]).join(' / '))+' (저장 지수 메타데이터 진단, 별도 실시간 신호 아님)','note'));
         }
       }
     }
     if(p.status==='INCOMPLETE'||p.status==='PARTIAL'){
       $('signalSearchStatus').textContent='선택 신호의 검증 자료 부족 · 0건으로 해석하지 마세요.';
       box.append(node('p','미확인: '+p.missing.map(x=>x.day+' '+(labels[x.signal]||x.signal)).join(' · '),'note'));
       if(p.missing.some(x=>x.day==='20261130'))box.append(node('p','11월 30일은 기존 연구에서 신호 선정 대상이 아닌 특성 계산 전용 거래일입니다. 해당 날짜를 포함한 기간은 완전한 결과로 표시하지 않습니다.','note'));
       if(p.missing.some(x=>x.signal.startsWith('pps_')))box.append(node('p','PPS는 검증된 과거 기록과 시각 확인 전향 기록만 지원합니다. 미검증 날짜를 신호 0건으로 해석하지 마세요.','note'));
       if(p.missing.some(x=>x.signal==='ai'))box.append(node('p','AI PRO v3는 2025-03-31~2026-11-20의 검증된 과거 재구성 범위만 지원합니다. 최신 조회에서는 AI PRO v3 선택을 해제하세요.','note'));
       if(p.status==='INCOMPLETE'){if(previewAvailable)appendPreviewControl(box,p,headers,rev);return;}
     }
     if(p.status!=='READY'&&p.status!=='PARTIAL')throw Error('status');
     if(p.status==='PARTIAL'){
       if(!Array.isArray(p.verified_days)||!Array.isArray(p.usable_days)||!p.usable_days.length)throw Error('coverage');
       $('signalSearchStatus').textContent='부분 검색 · '+p.rows.length+'건 확인 · 전체 신호 검증 '+p.verified_days.length+'/'+p.days.length+'일 · 검색 가능 '+p.usable_days.length+'일';
     }else $('signalSearchStatus').textContent='검색 완료 · '+p.rows.length+'건 (종목·신호일 기준)';
     if(!p.rows.length)box.append(node('p',p.status==='PARTIAL'?'검증된 신호에서 일치 결과 없음 · 미확인 신호는 판단 불가':'확인된 선택 조건 충족 신호 없음','recommend-empty'));
     const ranking=p.return_order;
     const ranked=ranking?.version==='NOVA-PPS-RETURN-ORDER-V1'&&ranking.research_only===true&&ranking.orders_enabled===false&&ranking.individual_prediction===false&&ranking.retrospective===true&&ranking.mature_cutoff==='20261126';
     if(p.rows.length)box.append(node('p','과거 연구 결과 · 종목별 적중률, AI 신뢰도와 미래 기대수익률은 이 조회에서 제공하지 않습니다.','note'));
     if(ranked&&p.rows.length)box.append(node('p','과거 5거래일 평균 순수익 높은 순 · 편도 비용 0.15% · 같은 종목의 여러 신호일은 별도 표시 · 2026-11-26까지 성숙 표본, 개별 종목 예상 수익률 아님','note'));
     let index=0,previous=Infinity,unranked=false;
     for(const x of p.rows){
       index++;
       if(ranked){
         const v=x.return_research;
         if(x.research_rank!==index||!v||!['AVAILABLE','UNAVAILABLE'].includes(v.status))throw Error('rank');
         if(v.status==='AVAILABLE'){
           if(unranked||!Number.isFinite(v.mean_net_pct)||v.mean_net_pct>previous||!Number.isInteger(v.known_n)||v.known_n<1||!['atr','energy','pro','core_eligible_scope'].includes(v.lane)||!['PPS','NOT_PPS','BASELINE_ONLY'].includes(v.cohort))throw Error('rank');
           previous=v.mean_net_pct;
         }else{if(v.mean_net_pct!==null||v.known_n!==null)throw Error('unknown');unranked=true;}
       }
       if(!/^\d{8}$/.test(x.day)||! /^[0-9A-Z]{6}\.K[SQ]$/.test(x.symbol)||!Array.isArray(x.signals)||!x.signals.length||x.signals.some(k=>!keys.includes(k)))throw Error('row');
       const name=typeof x.name==='string'&&x.name.trim()&&x.name.length<=70&&/^\d{8}$/.test(x.name_asof)?x.name.trim():'';
       const card=node('article','','recommend-card');card.append(node('strong',name||'종목명 미확인','recommend-name'),node('p',x.symbol+' · '+(x.symbol.endsWith('.KS')?'코스피':'코스닥')+' · '+x.day+' · '+x.signals.map(k=>labels[k]).join(' + '),'recommend-meta'));
       if(ranked){
         const v=x.return_research,ln={atr:'ATR',energy:'ENERGY',pro:'ENERGY PRO',core_eligible_scope:'5-Core 연구 범위'},cn={PPS:'PPS 결합',NOT_PPS:'PPS 미충족',BASELINE_ONLY:'기존 전략 전체 · PPS 미확인'};
         card.prepend(node('strong',v.status==='AVAILABLE'?'#'+index+' · 과거 평균 '+(v.mean_net_pct>=0?'+':'')+v.mean_net_pct.toFixed(2)+'%':'순위 산정 보류','recommend-meta'));
         if(v.status==='AVAILABLE')card.append(node('p',ln[v.lane]+' · '+cn[v.cohort]+' · 평가 '+v.known_n+'건'+(v.known_n<30?' · 소표본 주의':'')+' · 과거 집단 평균, 개별 예상 수익 아님','note'));
       }
       const g=x.pps_grade;
       if(g&&g.research_only===true&&g.orders_enabled===false&&['A','B','C','U'].includes(g.grade)){
         const labels={A:'ATR PPS 우선 검증군',B:'5-Core 범위 PPS 탐색군',C:'기존 후보 · PPS 미충족',U:'검증 자료 부족'};
         card.append(node('p','PPS '+g.grade+' · '+labels[g.grade]+' · 연구 등급, 상승 확률 아님','note'));
       }
       if(name)card.append(node('p','종목명 기준 '+x.name_asof+' · 과거 신호 발생 당시 명칭과 다를 수 있음','note'));
       if(/^\d{6}\.K[SQ]$/.test(x.symbol)){const btn=node('button','신호 발생일 차트 보기','recommend-open');btn.type='button';const open=()=>window.NOVAConnect?.openSignalDate(x.symbol,name||x.symbol,x.day,x.signals.map(k=>labels[k]));btn.onclick=open;card.addEventListener('click',e=>{if(!e.target.closest('button'))open();});card.append(btn);}
       box.append(card);
     }
     if(previewAvailable)appendPreviewControl(box,p,headers,rev);
   }catch(e){if(rev===revision){$('signalSearchResults').replaceChildren();$('signalSearchStatus').textContent=e.name==='AbortError'?'20초 응답 대기 종료 · 서버 처리 완료 여부 미확인 · 직접 재검색 가능':'검색 결과 검증 실패 · 신호 없음으로 해석하지 마세요.';}}
   finally{clearTimeout(timer);if(rev===revision){active=null;$('signalSearchRun').disabled=!selected().length;$('signalSearchRun').setAttribute('aria-busy','false');$('signalSearchCancel').disabled=true;}}
 }
 function appendPreviewControl(box,p,headers,rev){
   const group=node('section','','recommend-card');
   group.append(node('h3','최신일 KIS 가격자료 (별도 조회)'),node('p','확정 신호 검색과 분리된 가격 연구입니다. 조회 지연·실패는 위 신호 결과에 영향을 주지 않습니다.','note'));
   const button=node('button','KIS 가격자료 조회','secondary-button');button.type='button';
   const result=node('div','','nova-preview-result');result.setAttribute('aria-live','polite');group.append(button,result);box.append(group);
   button.onclick=async()=>{
     if(rev!==revision||previewActive)return;
     const controller=new AbortController();previewActive=controller;button.disabled=true;button.setAttribute('aria-busy','true');result.replaceChildren();
     const timer=setTimeout(()=>controller.abort(),12000);
     try{await appendPricePreview(result,p,headers,controller.signal,rev);}
     finally{clearTimeout(timer);if(rev===revision){previewActive=null;button.disabled=false;button.setAttribute('aria-busy','false');button.textContent='KIS 가격자료 다시 조회';}}
   };
 }
 async function appendPricePreview(box,p,headers,signal,rev){
   const section=node('section','','recommend-card');
   section.append(node('h3','최신일 KIS 가격 연구 · 선택 신호와 별도'),node('p','ATR·ENERGY·PRO·AI·PPS 발생 여부를 계산한 결과가 아닙니다. 거래량 미사용 · 매수 및 순위 제외.','note'));
   box.append(section);
   try{
     const r=await fetch('/api/research/hybrid-preview',{headers,credentials:'same-origin',cache:'no-store',signal});
     if(rev!==revision)return;
     if(!r.ok)throw Error('unavailable');
     const q=await r.json();if(rev!==revision)return;
     const day=p.day.slice(0,4)+'-'+p.day.slice(4,6)+'-'+p.day.slice(6);
     if(q.version!=='NOVA-HYBRID-ARCHIVE-PREVIEW-V1'||q.day!==day||q.marketwide!==false||q.selection_authorized!==false||q.orders_enabled!==false||q.db_write!==false||q.provider_calls!==0||!Array.isArray(q.rows)||q.rows.length>60||!Number.isInteger(q.observed_symbols))throw Error('invalid');
     const rows=q.rows.filter(x=>x.status==='PRICE_PREVIEW_ONLY'&&(p.market==='all'||(p.market==='kospi'&&x.symbol.endsWith('.KS'))||(p.market==='kosdaq'&&x.symbol.endsWith('.KQ'))));
     for(const x of rows){
       if(!/^[0-9]{6}[.]K[SQ]$/.test(x.symbol)||x.day!==day||x.research_only!==true||x.selection_authorized!==false||x.model_executed!==false||x.orders_enabled!==false||x.krx_latest_confirmed!==false||x.volume_used!==false||!x.metrics||!['return_1d_pct','return_5d_pct','prior_5d_high_distance_pct'].every(k=>Number.isFinite(x.metrics[k])))throw Error('row');
     }
     section.append(node('p','저장 관측 '+q.observed_symbols+'종목 · 선택 시장 가격 연구 '+rows.length+'종목 · 최대 60종목 표본, 전체시장 검색 아님','note'));
     for(const x of rows){
       const m=x.metrics,card=node('article','','recommend-card');
       const pct=v=>(v>0?'+':'')+v.toFixed(2)+'%';
       card.append(node('strong',x.symbol,'recommend-name'),node('p','1일 '+pct(m.return_1d_pct)+' · 5일 '+pct(m.return_5d_pct)+' · 직전 5일 고점 대비 '+pct(m.prior_5d_high_distance_pct),'recommend-meta'));
       section.append(card);
     }
     if(!rows.length)section.append(node('p','이용 가능한 저장 가격자료 없음 · 선택 신호 0건을 의미하지 않습니다.','note'));
   }catch(e){if(rev===revision)section.append(node('p','조기 가격자료 조회 불가 · 확정 신호 결과와 별도','note'));}
 }
 function init(){
   if(!$('signalSearchRun'))return;
   $('signalSearchLatest').onclick=()=>{$('signalSearchDay').value='';reset('최신 완료 거래일로 검색합니다.');void run();};
   $('signalSearchRun').onclick=run;$('signalSearchCancel').onclick=()=>reset('화면 조회 취소 · 서버 처리 종료 여부는 확인되지 않았습니다.');
   $('signalSearchAll').onclick=()=>{const inputs=[...$('signalSearchKinds').querySelectorAll('input')];const next=!inputs.every(x=>x.checked);inputs.forEach(x=>x.checked=next);reset();};
   for(const id of ['signalSearchMarket','signalSearchKinds','signalSearchMode','signalSearchDay','signalSearchLookback'])$(id).addEventListener('change',()=>reset());
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
