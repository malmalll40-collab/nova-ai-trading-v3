/* Manual, authenticated research-only index breadth. No provider requests. */
'use strict';
(()=>{
 const $=id=>document.getElementById(id);
 const count=v=>Number.isSafeInteger(v)&&v>=0?String(v):'미확인';
 const day=v=>typeof v==='string'&&/^\d{8}$/.test(v)?v.slice(0,4)+'-'+v.slice(4,6)+'-'+v.slice(6):'미확인';
 const num=v=>typeof v==='number'&&Number.isFinite(v)?v.toFixed(2):'미확인';
 function add(box,t){const p=document.createElement('p');p.className='note';p.textContent=t;box.append(p);}
 let busy=false,rev=0;
 async function refresh(){
  if(busy)return;
  const b=$('sectorProgramRefresh'),s=$('sectorProgramStatus'),box=$('sectorProgramResult');
  box.replaceChildren();
  if(window.NOVA_PREVIEW_DATA){s.textContent='체험판: 실제 자료를 조회하지 않습니다.';return;}
  const id=++rev;busy=true;b.disabled=true;b.setAttribute('aria-busy','true');s.textContent='저장 자료 검증 중…';
  const c=new AbortController(),timer=setTimeout(()=>c.abort(),15000);
  try{
   const headers={};try{const t=sessionStorage.getItem('nova3-token');if(t)headers.Authorization='Bearer '+t;}catch{}
   const response=await fetch('/api/research/sector-program-dashboard',{credentials:'same-origin',headers,cache:'no-store',signal:c.signal});
   if(id!==rev)return;
   if(response.status===401){s.textContent='로그인 필요';return;}
   if(response.status===429){s.textContent='요청 제한 · 잠시 후 수동 조회';return;}
   if(!response.ok)throw Error('request');
   const p=await response.json();if(id!==rev)return;
   if(p.version!=='NOVA-ROLLING-INDEX-RESEARCH-V1'||p.research_only!==true||p.orders_enabled!==false||p.live_promotion_authorized!==false||p.provider_calls!==0||p.membership_verified!==false||p.program_data_verified!==false||!Array.isArray(p.missing_days))throw Error('schema');
   add(box,'공개 대상 '+day(p.latest_eligible_day)+' / 검증 자료 '+day(p.latest_verified_day));
   add(box,'최신 연속 '+count(p.contiguous_latest_sessions)+'거래일 · 검증 '+count(p.verified_sessions)+' / '+count(p.expected_sessions)+'일 · 누락 '+count(p.missing_days.length)+'일');
   for(const m of ['KOSPI','KOSDAQ']){
    const h=document.createElement('h4');h.textContent=m+' 계열 지수';box.append(h);
    for(const n of ['1','5','20']){
     const v=p.markets?.[m]?.[n];if(!v)throw Error('schema');
     if(v.state==='INSUFFICIENT_CONTIGUOUS_HISTORY'){add(box,n+'거래일 · 연속 자료 부족');continue;}
     if(v.state!=='READY'||!Number.isSafeInteger(v.indices)||v.indices<0||!Number.isSafeInteger(v.outperforming)||!Number.isSafeInteger(v.underperforming)||!Number.isSafeInteger(v.equal)||[v.outperforming,v.underperforming,v.equal].some(x=>x<0)||v.outperforming+v.underperforming+v.equal!==v.indices)throw Error('schema');
     add(box,n+'거래일 · 시장보다 강함 '+count(v.outperforming)+' / '+count(v.indices)+'개 · 중앙 초과수익률 '+num(v.median_excess_pp)+'%p');
    }
   }
   add(box,'프로그램 매매: 실자료 미확보 · 종목별 업종 소속 및 산업 분류 미검증. 기존 매수신호 미반영.');
   s.textContent='조회 완료 · '+String(p.queried_at||'')+' · 연구 전용';
  }catch(e){if(id===rev){box.replaceChildren();s.textContent=e.name==='AbortError'?'조회 시간 초과':'연구 자료 조회 실패 · 결과 숨김';}}
  finally{clearTimeout(timer);busy=false;b.disabled=false;b.setAttribute('aria-busy','false');}
 }
 function init(){const b=$('sectorProgramRefresh');if(!b)return;b.onclick=refresh;const a=$('authBadge');if(a)new MutationObserver(()=>{if(['required','unknown','preview'].includes(a.dataset.state)){rev++;$('sectorProgramResult').replaceChildren();$('sectorProgramStatus').textContent='인증 재확인 필요';}}).observe(a,{attributes:true,attributeFilter:['data-state']});}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
