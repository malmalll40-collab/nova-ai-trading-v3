/* Manual, independent research preview. No automatic scan, signal or ranking. */
'use strict';
(()=>{
 const $=id=>document.getElementById(id);
 const node=(tag,text,cls)=>{const el=document.createElement(tag);el.textContent=text;if(cls)el.className=cls;return el;};
 let busy=false;
 const pct=v=>Number.isFinite(v)?(v>0?'+':'')+v.toFixed(2)+'%':'미확인';
 async function load(){
   if(busy)return;
   const btn=$('hybridPreviewLoad'),status=$('hybridPreviewStatus'),box=$('hybridPreviewResults');
   box.replaceChildren();
   if(window.NOVA_PREVIEW_DATA){status.textContent='체험판에서는 실제 연구자료를 조회하지 않습니다.';return;}
   busy=true;btn.disabled=true;status.textContent='저장된 최신 가격 연구자료 확인 중…';
   const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),20000);
   try{
     const headers={};try{const token=sessionStorage.getItem('nova3-token');if(token)headers.Authorization='Bearer '+token;}catch{}
     const response=await fetch('/api/research/hybrid-preview',{headers,credentials:'same-origin',cache:'no-store',signal:controller.signal});
     if(!response.ok){status.textContent=response.status===401?'로그인 필요':response.status===409?'다른 연구 조회 진행 중 · 수동 재시도 가능':'저장 자료 확인 불가 · 추천 0건 아님';return;}
     const p=await response.json();
     if(p.version!=='NOVA-HYBRID-ARCHIVE-PREVIEW-V1'||p.marketwide!==false||p.selection_authorized!==false||p.orders_enabled!==false||p.db_write!==false||p.provider_calls!==0||!Array.isArray(p.rows)||!Array.isArray(p.conflicts)||!Array.isArray(p.missing_archive_days)||!Array.isArray(p.sessions)||p.sessions.length!==6||!/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(p.day)||!Number.isInteger(p.observed_symbols)||!Number.isInteger(p.ready)||p.rows.length>60||p.ready!==p.rows.filter(r=>r.status==='PRICE_PREVIEW_ONLY').length)throw Error('invalid');
     status.textContent=p.day+' · 저장 관측 '+p.observed_symbols+'종목 / 가격 연구 '+p.ready+'종목 · 최대 60종목 표본, 전체시장 범위 아님';
     box.append(node('p','최신 KRX 가격 및 기업행사 교차검증 전 · 거래량 미사용 · 매수신호 및 순위 아님','note'));
     if(p.missing_archive_days.length)box.append(node('p','누락 연구일: '+p.missing_archive_days.join(', '),'note'));
     if(p.conflicts.length)box.append(node('p','충돌 관측 제외 '+p.conflicts.length+'종목','note'));
     if(!p.rows.length)box.append(node('p','조회 가능한 저장 관측 없음 · 상승 후보가 없다는 의미가 아닙니다.','note'));
     for(const r of p.rows){
       if(!/^[0-9]{6}[.]K[SQ]$/.test(r.symbol)||r.day!==p.day||r.research_only!==true||r.orders_enabled!==false||r.selection_authorized!==false||r.model_executed!==false||r.krx_latest_confirmed!==false||r.volume_used!==false||!['PRICE_PREVIEW_ONLY','BLOCKED'].includes(r.status))throw Error('row');
       const card=node('article','','recommend-card');
       card.append(node('strong',r.symbol,'recommend-name'));
       if(r.status==='PRICE_PREVIEW_ONLY'){
         const m=r.metrics;
         if(!m||!['return_1d_pct','return_5d_pct','prior_5d_high_distance_pct'].every(k=>Number.isFinite(m[k])))throw Error('metric');
         card.append(node('p','1일 '+pct(m.return_1d_pct)+' · 5일 '+pct(m.return_5d_pct)+' · 직전 5일 고점 대비 '+pct(m.prior_5d_high_distance_pct),'recommend-meta'));
         const b=node('button','종목 차트 보기','recommend-open');b.type='button';b.onclick=()=>window.NOVAConnect?.openRecommendation(r.symbol,r.symbol);card.append(b);
       }else{
         card.append(node('p','연구 보류 · '+({HISTORY_GAP:'직전 KRX 자료 부족',HISTORY_SHARE_CHANGE:'과거 주식수 변동',HISTORY_PRICE_CHAIN:'과거 종가 연결 불일치',IDENTITY:'종목·거래일 불일치',INVALID_INPUT:'입력 검증 실패'}[r.reason]||'검증 자료 부족'),'note'));
       }
       box.append(card);
     }
   }catch(e){box.replaceChildren();status.textContent=e.name==='AbortError'?'조회 시간 초과 · 수동 재시도 가능':'가격 연구 결과 검증 실패';}
   finally{clearTimeout(timer);busy=false;btn.disabled=false;}
 }
 function init(){const btn=$('hybridPreviewLoad');if(btn)btn.onclick=load;}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
