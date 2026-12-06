/* AAE manual authenticated research dashboard. Never starts collection or training. */
'use strict';
(()=>{
 const $=id=>document.getElementById(id);
 const labels={atr:'ATR',energy:'ENERGY',pro:'PRO',atr_pps:'ATR + PPS',energy_pps:'ENERGY + PPS',pro_pps:'PRO + PPS',adaptive:'동적 가중치'};
 const states={REFERENCE:'비교 기준',HOLD:'보류',RESEARCH_REVIEW_ONLY:'추가 연구 후보',REVIEW_REQUIRED:'성능 재검토',WAIT_FOR_EVIDENCE:'자료 확보 대기',OFFLINE_REVIEW_CANDIDATE:'오프라인 검토 후보',BASELINE_MONITOR:'기준 전략 관찰'};
 function el(tag,t,cls){const n=document.createElement(tag);n.textContent=t;if(cls)n.className=cls;return n;}
 const pct=x=>typeof x==='number'&&Number.isFinite(x)?x.toFixed(2)+'%':'미확인';
 const count=x=>Number.isSafeInteger(x)&&x>=0?x.toLocaleString('ko-KR'):'미확인';
 const day=x=>typeof x==='string'&&/^\d{8}$/.test(x)?x.replace(/^(\d{4})(\d{2})(\d{2})$/,'$1-$2-$3'):'미확인';
 function section(box,title,lines){const s=el('section','','recommend-card');s.append(el('h4',title));for(const t of lines)s.append(el('p',t,'note'));box.append(s);return s;}
 let busy=false,generation=0;
 const summaryBoxes=()=>[...document.querySelectorAll('[data-aae-summary]')];
 const controls=()=>[$('aaeDashboardRefresh'),...document.querySelectorAll('[data-aae-refresh]')].filter(Boolean);
 function sharedStatus(message){for(const box of summaryBoxes()){box.replaceChildren(el('p',message,'note'));}const db=$('novaConnectionDb');if(db)db.textContent=message;}
 function renderShared(p){
   const db=$('novaConnectionDb');if(db)db.textContent='연구 DB 읽기 성공 · '+String(p.queried_at||'시각 미확인')+' (마지막 조회)';
   const w=p.collection;
   const lines=[['공개 허용 대상',day(w.latest_eligible_day)],['주식 실제 저장일',day(w.stock_latest_reported)],['ETF 실제 저장일',day(w.etf_latest_reported)],['연구 누락 거래일','주식 '+count(w.stock_missing.length)+'일 / ETF '+count(w.etf_missing.length)+'일'],['미래 기록 저장일 수',count(p.prospective_receipt_days)+'일']];
   for(const box of summaryBoxes()){
     box.replaceChildren();
     for(const [label,value] of lines){const row=el('div','','scan-overview');row.append(el('span',label),el('span',value));box.append(row);}
     box.append(el('p','조회 시각 '+String(p.queried_at||'미확인')+' · 운영 저장 메타데이터 기준. 추천 기준일 및 현재가와 별도. 미래 기록 수는 성과가 아닙니다.','note'));
   }
 }
 function invalidate(){generation++;sharedStatus('인증 상태 재확인 필요 · 자료 상태를 다시 조회하세요.');$('aaeDashboardResult')?.replaceChildren();if($('aaeDashboardStatus'))$('aaeDashboardStatus').textContent='자료 상태 재조회 필요';}
 async function refresh(){
   if(busy)return;
   const b=$('aaeDashboardRefresh'),status=$('aaeDashboardStatus'),box=$('aaeDashboardResult');
   const rev=++generation;
   box.replaceChildren();
   if(window.NOVA_PREVIEW_DATA){status.textContent='체험판에서는 실제 DB를 조회하지 않습니다.';sharedStatus(status.textContent);return;}
   busy=true;controls().forEach(x=>{x.disabled=true;x.setAttribute('aria-busy','true');});status.textContent='Neon 연구 기록 확인 중…';sharedStatus(status.textContent);
   const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),20000);
   try{
     const headers={};try{const token=sessionStorage.getItem('nova3-token');if(token)headers.Authorization='Bearer '+token;}catch{}
     const r=await fetch('/api/research/aae-dashboard',{headers,credentials:'same-origin',cache:'no-store',signal:controller.signal});
     if(rev!==generation)return;
     if(!r.ok){status.textContent=r.status===401?'로그인 필요 · 연결 설정 확인':'AAE 상태 확인 실패 · 기존 성과 정상 여부 판단 불가';return;}
     const p=await r.json(),w=p.collection;if(rev!==generation)return;
     if(p.version!=='NOVA-AAE-DASHBOARD-V1'||p.orders_enabled!==false||p.training_started!==false||p.live_promotion_authorized!==false||p.live_rollback_authorized!==false||w?.physical_delete_enabled!==false||!Array.isArray(p.strategies)||!Array.isArray(w.stock_missing)||!Array.isArray(w.etf_missing))throw Error('invalid');
     section(box,'일봉 수집 · 보관 상태',[
       '주식 최신 저장 '+day(w.stock_latest_reported)+' · 추가 '+count(w.stock_rows)+'행',
       'ETF '+(w.etf_table_present&&w.etf_rows>0?'최신 저장 '+day(w.etf_latest_reported):'서버 신규 수집 미확인')+' · 추가 '+count(w.etf_rows)+'행',
       '최신 공개 대상 '+day(w.latest_eligible_day)+' · 주식 누락 '+count(w.stock_missing.length)+'일 / ETF 누락 '+count(w.etf_missing.length)+'일',
       '공통 연속 메타데이터 기준 '+day(w.common_contiguous_metadata_day)+' · 보관 시작일 미리보기 '+day(w.preview_cutoff_inclusive),
       '원본 전체 재검증·독립 백업 복원 미완료 · 자동 삭제 차단',
       '현재 DB '+(Number.isFinite(p.database_bytes)?(p.database_bytes/1048576).toFixed(1)+' MiB':'미확인')+' · 계정 전체 용량 아님'
     ]);
     const s=section(box,'기존 전략 과거 성과',[
       '검증 기간 '+day(p.reference_scope?.first_day)+' ~ '+day(p.reference_scope?.last_day),
       '5거래일 · 편도 비용 0.15% · 수익률 양수 비율 · 위험은 최대 하락폭 3% 이상 또는 결과 미확인 포함',
       '과거 검증 집단 평균이며 미래 상승 확률이 아닙니다. PPS·전략 간 중복 표본이 있습니다.',
       '추가 7년 PPS 검증은 4개 연구 범위 모두 채택 보류 · AI 연구실의 PPS 가격 위치 복합 신호에서 장기 결과 확인'
     ]);
     const table=el('table','','');table.style.cssText='width:100%;border-collapse:collapse;text-align:right;font-size:13px;white-space:nowrap';
     table.append(el('caption','동일 연구 범위 비교 · 순위 및 추천 아님','note'));
     const thead=el('thead',''),tr=el('tr','');
     for(const title of ['전략 / 상태','표본','순수익','수익 비율','위험']){const th=el('th',title);th.scope='col';th.style.padding='8px 6px';tr.append(th);}
     thead.append(tr);table.append(thead);const body=el('tbody','');
     const seen=new Set();
     for(const x of p.strategies){
       if(!Object.hasOwn(labels,x.lane)||!Object.hasOwn(states,x.status)||seen.has(x.lane))throw Error('strategy');
       seen.add(x.lane);
       const row=el('tr','');const th=el('th','');th.scope='row';th.style.cssText='padding:8px 6px;text-align:left;border-top:1px solid var(--line)';
       th.append(el('div',labels[x.lane]),el('div',states[x.status],'note'));row.append(th);
       for(const v of [count(x.known),pct(x.mean_net_pct),pct(x.win_pct),pct(x.conservative_bad_pct)]){const td=el('td',v);td.style.cssText='padding:8px 6px;border-top:1px solid var(--line)';row.append(td);}
       body.append(row);
     }
     if(seen.size){table.append(body);const wrap=el('div','');wrap.style.cssText='overflow-x:auto;max-width:100%';wrap.tabIndex=0;wrap.setAttribute('role','region');wrap.setAttribute('aria-label','전략 성과 비교표 가로 스크롤');wrap.append(table);s.append(wrap);}
     else s.append(el('p','등록된 전략 성과 기록 없음 · 미래 성과 미확인','note'));
     const q=p.relearn_plan;
     const t=section(box,'미래 검증 및 재학습',[
       '저장된 미래 신호일 '+count(p.prospective_receipt_days)+'일 · 기록 수이며 실제 성과 검증 아님',
       q?'최근 재검토 계획 · '+(q.matches_current_review?'현재 연구 버전 일치':'이전 연구 버전 · 참고만'):'재학습 검토 계획 미등록',
       q?'성과 확인 거래일 '+count(q.mature_days)+'일':'미래 성과 확인 대기',
       '실제 재학습·전략 자동 승격·운영 자동 복원 비활성'
     ]);
     if(q)for(const [k,v] of Object.entries(q.states)){if(!Object.hasOwn(labels,k)||!Object.hasOwn(states,v))throw Error('plan');t.append(el('p',labels[k]+' · '+states[v],'note'));}
     section(box,'연구 기록 무결성',['저장된 연구 버전 '+count(p.review_count)+'개','최근 연구 해시 '+(typeof p.review_head_sha256==='string'?p.review_head_sha256.slice(0,12)+'…':'미등록'),'기록 해시 검증 · 전체 시스템 복원 검증과는 별개']);
     renderShared(p);
     status.textContent='조회 완료 · '+String(p.queried_at||'')+' · 연구 전용';
   }catch(e){if(rev===generation){box.replaceChildren();status.textContent=e.name==='AbortError'?'AAE 조회 시간 초과':'AAE 자료 검증 실패 · 결과 숨김';}}
   finally{clearTimeout(timer);busy=false;controls().forEach(x=>{x.disabled=false;x.setAttribute('aria-busy','false');});if(rev===generation&&!status.textContent.startsWith('조회 완료'))sharedStatus(status.textContent);}
 }
 let configGeneration=0,configBusy=false;
 function resetConnection(){configGeneration++;const out=$('novaConnectionProviders');if(out)out.textContent='인증 상태 재확인 필요 · API 설정 미확인';}
 async function refreshConnection(){
   const btn=$('novaConnectionRefresh'),out=$('novaConnectionProviders');
   if(configBusy||!btn||!out)return;
   if(window.NOVA_PREVIEW_DATA){out.textContent='체험판에서는 실제 연결을 조회하지 않습니다.';return;}
   const rev=++configGeneration;configBusy=true;btn.disabled=true;btn.setAttribute('aria-busy','true');out.textContent='서버 API 설정 확인 중…';
   const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),12000);
   try{
     const headers={};try{const token=sessionStorage.getItem('nova3-token');if(token)headers.Authorization='Bearer '+token;}catch{}
     const response=await fetch('/api/status',{headers,credentials:'same-origin',cache:'no-store',signal:controller.signal});
     if(rev!==configGeneration)return;
     if(response.status===401){out.textContent='로그인 필요 · 상단 설정 확인';return;}
     if(!response.ok)throw Error('status');
     const p=await response.json();if(rev!==configGeneration)return;
     const fields=[['KIS','kis_configured'],['KRX','krx_configured'],['금융위원회','fsc_configured'],['DART','dart_configured']];
     if(fields.some(([,k])=>typeof p[k]!=='boolean')||p.real_orders!==false)throw Error('schema');
     out.replaceChildren(el('p','서버 응답 확인 · '+String(p.server_time_utc||'시각 미확인'),'note'));
     for(const [label,k] of fields){const row=el('div','','scan-overview');row.append(el('span',label),el('span',p[k]?'설정됨 · 호출 미검증':'미설정'));out.append(row);}
     out.append(el('p','API 키 설정 여부만 확인합니다. 실제 공급원 접속 시험은 실행하지 않습니다.','note'));
   }catch(e){if(rev===configGeneration)out.textContent=e.name==='AbortError'?'서버 상태 조회 시간 초과':'서버 API 설정 조회 실패 · 상태 미확인';}
   finally{clearTimeout(timer);configBusy=false;btn.disabled=false;btn.setAttribute('aria-busy','false');}
 }
 function init(){
   controls().forEach(b=>b.onclick=refresh);
   const btn=$('novaConnectionRefresh');if(btn)btn.onclick=refreshConnection;
   const auth=$('authBadge'),label=$('novaConnectionAuth');
   function syncAuth(){if(!auth)return;if(label)label.textContent=$('authBadgeText')?.textContent||'미확인';if(['required','unknown','preview'].includes(auth.dataset.state)){invalidate();resetConnection();}}
   if(auth){new MutationObserver(syncAuth).observe(auth,{attributes:true,attributeFilter:['data-state']});if(label)label.textContent=$('authBadgeText')?.textContent||'미확인';}
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
