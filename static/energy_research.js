/* Authenticated, fixed historical date-only report; no KIS calls, browser memory only. */
(function(){
'use strict';
function validateReport(r){
 if(!r||r.status!=='READY'||r.cutoff!=='20261127'||r.rule!=='ATR_FIRST_TOP2_THEN_ATR5_LT_ATR20_AND_RET5_GT_ZERO'||r.research_only!==true||r.historical_only!==true||r.price_verified!==false||r.orders_enabled!==false||!Array.isArray(r.rows)||r.rows.length!==178)throw Error('REPORT_FORMAT');
 let last='~';
 for(const x of r.rows){
  if(!x||typeof x.day!=='string'||!/^\d{8}$/.test(x.day)||x.day<'20240701'||x.day>'20261127'||typeof x.symbol!=='string'||!/^\d{6}\.K[SQ]$/.test(x.symbol))throw Error('REPORT_ROW');
  const key=x.day+','+x.symbol;if(key>=last)throw Error('REPORT_ORDER');last=key;
 }
 return r.rows;
}
function validatePro(r,base){
 if(r?.pro_status!=='READY'||r.pro_rule!=='ENERGY_FIXED_MEDIAN_TWO_OF_THREE'||!Array.isArray(r.pro_rows)||r.pro_rows.length!==90)throw Error('PRO_FORMAT');
 const keys=new Set(base.map(x=>x.day+','+x.symbol));let last='~';
 for(const x of r.pro_rows){
  const key=x?.day+','+x?.symbol;if(!keys.has(key)||key>=last)throw Error('PRO_SUBSET');last=key;
 }
 return r.pro_rows;
}
function validateAI(r,pro){
 if(r?.ai_v3_status!=='READY'||r.ai_v3_version!=='V3-20261202'||!Array.isArray(pro)||!Array.isArray(r.ai_v3_rows)||r.ai_v3_rows.length!==48)throw Error('AI_FORMAT');
 const keys=new Set(pro.map(x=>x.day+','+x.symbol)),seen=new Set();
 for(const x of r.ai_v3_rows){if(!x||!keys.has(x.day+','+x.symbol)||seen.has(x.day)||!['LEARNED_FILTER','BASELINE_FALLBACK'].includes(x.mode))throw Error('AI_SUBSET');seen.add(x.day);}
 return r.ai_v3_rows;
}
function aiMode(rows,symbol,stamp,partial,displayOnly){
 if(!matches(rows,symbol,stamp,partial,displayOnly))return null;
 const day=String(stamp||'').slice(0,10).replace(/-/g,'');
 return rows.find(r=>r.day===day&&r.symbol===symbol)?.mode||null;
}
function matches(rows,symbol,stamp,partial,displayOnly){
 if(partial||displayOnly||!Array.isArray(rows)||typeof symbol!=='string'||!/^\d{6}\.K[SQ]$/.test(symbol))return false;
 const day=String(stamp||'').slice(0,10).replace(/-/g,'');
 return rows.some(r=>r.symbol===symbol&&r.day===day);
}
// null = source unavailable; [] = verified no records for this symbol.
function symbolRecords(records,symbol){
 if(!Array.isArray(records)||!/^\d{6}\.K[SQ]$/.test(symbol||''))return null;
 return records.filter(r=>r.symbol===symbol).map(r=>({day:r.day,mode:r.mode||null})).sort((a,b)=>a.day.localeCompare(b.day));
}
function signalTarget(records,anchor,direction){
 if(!Array.isArray(records)||!records.length)return null;
 if(direction==='latest')return records.at(-1).day;
 if(direction==='previous')return records.filter(r=>r.day<anchor).at(-1)?.day||null;
 if(direction==='next')return records.find(r=>r.day>anchor)?.day||null;
 return null;
}
if(typeof module!=='undefined'&&module.exports)module.exports={validateReport,validatePro,matches,validateAI,aiMode,symbolRecords,signalTarget};
if(typeof document==='undefined')return;
const $=id=>document.getElementById(id), status=$('energyHistoryStatus'), table=$('energyHistoryRows'), code=$('energyHistoryCode'), button=$('energyHistoryLoad');
let rows=null,proRows=null,aiRows=null,pending=null;
function showAI(r){
 const status=$('aiProResearchStatus'),summary=$('aiProResearchMetrics'),shadow=$('aiProShadowStatus'),rec=$('aiProRecommendStatus');
 if(status)status.textContent=aiRows?'AI PRO v3 과거 선정일 48건 확인 · ML 적용과 기존 전략 유지 구분':'AI PRO v3 기록 미확인 · 기존 PRO 유지';
 if(summary){const m=r.ai_v3_metrics?.pro_first_up_nested,b=r.ai_v3_metrics?.pro_first_up;summary.textContent=aiRows&&m&&b?'동일 402거래일: 기존 '+b.signals+'건 / '+(100*b.clean/b.signals).toFixed(2)+'% → v3 '+m.signals+'건 / '+(100*m.clean/m.signals).toFixed(2)+'% · 확인 평균 '+Number(m.mean_net_pct).toFixed(2)+'% · 위험 '+(100*m.risk/m.signals).toFixed(2)+'%':'성과 기록 미확인';}
 if(rec)rec.textContent=r.ai_shadow_status==='RECORDED'?'AI PRO 연구일 '+r.ai_shadow_day+' · 후보 '+r.ai_shadow_chosen_count+'/'+r.ai_shadow_base_count+'건 · '+(r.ai_shadow_mode==='LEARNED_FILTER'?'ML 필터':'기존 전략 유지')+' · 추천 순위 미반영':'신규 학습 결과 미확인 · 기존 추천 유지';
 if(shadow){const t=r.ai_shadow_tracking;shadow.textContent=r.ai_shadow_status==='RECORDED'?'최근 연구 기준일 '+r.ai_shadow_day+' · '+(r.ai_shadow_mode==='LEARNED_FILTER'?'ML 필터':'기존 전략 유지')+' · 후보 '+r.ai_shadow_chosen_count+'/'+r.ai_shadow_base_count+'건 · 학습 '+r.ai_shadow_training_rows+'건 · 이전 기록 '+(t?.recorded_sessions??0)+'일 / 성과 확정 '+(t?.mature_sessions??0)+'일 · 미래 독립검증 아님':'신규 자료 학습 기록 '+(r.ai_shadow_status==='NOT_RECORDED'?'아직 없음':'미확인');}
}
function headers(){const h={};try{const t=sessionStorage.getItem('nova3-token');if(t)h.Authorization='Bearer '+t;}catch{}return h;}
function show(){
 if(!table)return;table.replaceChildren();if(!rows)return;
 const q=(code?.value||'').trim().toUpperCase();
 const selected=rows.filter(r=>!q||r.symbol.includes(q));
 const summary=document.createElement('p');summary.textContent='검색 '+selected.length+'건 / 전체 '+rows.length+'건 · PRO '+(proRows?proRows.filter(r=>!q||r.symbol.includes(q)).length+'건':'미조회')+' · 최신 연구일 '+(rows[0]?.day||'미확인');table.append(summary);
 for(const r of selected.slice(0,40)){const p=document.createElement('p');p.textContent=r.day.slice(0,4)+'-'+r.day.slice(4,6)+'-'+r.day.slice(6,8)+' · '+r.symbol+' · 상승에너지 과거 선정일'+(matches(proRows,r.symbol,r.day,false,false)?' · PRO ★':'')+(aiMode(aiRows,r.symbol,r.day,false,false)==='LEARNED_FILTER'?' · AI PRO ★':aiMode(aiRows,r.symbol,r.day,false,false)==='BASELINE_FALLBACK'?' · AI PRO ☆ 기존 유지':'');const jump=document.createElement('button');jump.type='button';jump.className='secondary-button';jump.textContent='차트 이동';jump.addEventListener('click',()=>{document.querySelector('[data-view="analyze"]')?.click();void window.NOVACandles?.jumpDate?.(r.day.slice(0,4)+'-'+r.day.slice(4,6)+'-'+r.day.slice(6,8),r.symbol);});p.append(' ',jump);table.append(p);}
 if(selected.length>40){const p=document.createElement('p');p.textContent='최근 40건 표시 · 종목코드를 입력하면 해당 종목의 기록을 조회할 수 있습니다.';table.append(p);}
}
async function load(force=false){
 if(rows&&proRows&&aiRows&&!force)return true;if(pending)return pending;
 if(button)button.disabled=true;if(status)status.textContent='Neon 연구 기록 조회 중';
 const ctrl=new AbortController();const timer=setTimeout(()=>ctrl.abort(),8000);
 pending=(async()=>{
  try{
   const resp=await fetch('/api/research/energy-history',{headers:headers(),credentials:'same-origin',cache:'no-store',signal:ctrl.signal});
   if(!resp.ok)throw Error('HTTP '+resp.status);
   const report=await resp.json();rows=validateReport(report);try{proRows=validatePro(report,rows);}catch{proRows=null;}try{aiRows=validateAI(report,proRows);}catch{aiRows=null;}showAI(report);if(status)status.textContent='연구 기록 178건 확인 · PRO '+(proRows?'90건 확인':'조회 불가')+' · 2026-11-27 기준 고정 연구';
   show();window.NOVACandles?.render();return true;
  }catch(e){
   if(status)status.textContent='연구 기록 조회 실패 · 로그인 및 DB 상태 확인 후 다시 조회하세요';
   return false;
  }finally{clearTimeout(timer);if(button)button.disabled=false;pending=null;}
 })();return pending;
}
window.NOVAEnergyHistory={load,loaded:()=>rows!==null,proLoaded:()=>proRows!==null,aiLoaded:()=>aiRows!==null,aiMode:(...args)=>aiMode(aiRows,...args),matchPro:(symbol,stamp,partial,displayOnly)=>matches(proRows,symbol,stamp,partial,displayOnly),match:(symbol,stamp,partial,displayOnly)=>matches(rows,symbol,stamp,partial,displayOnly),count:symbol=>rows?rows.filter(r=>r.symbol===symbol).length:null,records:(kind,symbol)=>symbolRecords(({energy:rows,pro:proRows,ai:aiRows})[kind],symbol),signalTarget};
$('aiProRecommendLoad')?.addEventListener('click',()=>void load(true));
button?.addEventListener('click',()=>void load(true));code?.addEventListener('input',show);
document.getElementById('energyChartOverlay')?.addEventListener('change',()=>window.NOVACandles?.render());
})();
