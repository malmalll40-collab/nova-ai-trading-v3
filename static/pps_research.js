/* PPS research display only. No requests, storage, live signal changes or orders. */
(function(){
'use strict';
const protocol='NOVA-PPS-20261205-V1';
const params={position120_lower:1/3,position120_upper:2/3,position20_lower:2/3,peer_rank_min:.7,peer_count_min:100,core_position120_min:.9,volume_ratio_min:1.1,atr_ratio_max:.04,ema_distance_max:1.5,core_score_min:3,hold_sessions:5,cost_bps_per_side:15};
const keys=['p20','p120','atr_pct','vr','dist_atr','peer_rs'];
const lanes=['atr','energy','pro','core_eligible_scope'];
const names={atr:'ATR',energy:'ENERGY',pro:'ENERGY PRO',core_eligible_scope:'5-Core 연구 범위'};
const codeOK=c=>typeof c==='string'&&/^[0-9A-Z]{6}$/.test(c);
const shaOK=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s);
function dateOK(d){
 if(typeof d!=='string'||!/^\d{8}$/.test(d))return false;
 const t=d.slice(0,4)+'-'+d.slice(4,6)+'-'+d.slice(6,8);
 const x=new Date(t+'T00:00:00Z');return Number.isFinite(+x)&&x.toISOString().slice(0,10)===t;
}
function validate(p){
 if(!p||p.protocol!==protocol||p.kind!=='PREOPEN_RESEARCH_DRAFT'||p.research_only!==true||p.orders_enabled!==false||p.external_timestamp_verified!==false||p.prospective_receipt!==false||p.ai_lane_status!=='NOT_AVAILABLE'||!shaOK(p.source_sha256))throw Error('identity');
 if(!p.parameters||Object.keys(p.parameters).length!==Object.keys(params).length||!Object.keys(params).every(k=>p.parameters[k]===params[k]))throw Error('params');
 if(!dateOK(p.decision_day)||p.decision_day<'20261207'||p.decision_day>'20261229'||!dateOK(p.entry_day)||p.entry_day<=p.decision_day||p.entry_day>'20261230')throw Error('date');
 const s=p.selection;if(!s||s.day!==p.decision_day||s.orders_enabled!==false||s.activation_authorized!==false||!Array.isArray(p.records)||p.records.length>5000||!Number.isInteger(s.eligible_count)||s.eligible_count<p.records.length)throw Error('selection');
 for(const k of lanes.slice(0,3)){
  if(!Array.isArray(s[k])||s[k].length>2||new Set(s[k]).size!==s[k].length||!s[k].every(codeOK))throw Error('selection');
 }
 if(!s.energy.every(c=>s.atr.includes(c))||!s.pro.every(c=>s.energy.includes(c)))throw Error('subset');
 const seen=new Set();
 for(const r of p.records){
  if(!r||!codeOK(r.code)||seen.has(r.code)||!Array.isArray(r.lanes)||!r.lanes.length||new Set(r.lanes).size!==r.lanes.length||!r.lanes.every(k=>lanes.includes(k)))throw Error('row');
  seen.add(r.code);
  for(const k of lanes.slice(0,3))if(r.lanes.includes(k)!==s[k].includes(r.code))throw Error('lane');
  if(r.status==='UNAVAILABLE'){
   if(r.features!==null||r.selected_pps!==null||r.core_pps!==null||r.score!==null||![null,'KOSPI','KOSDAQ'].includes(r.market))throw Error('missing');
   continue;
  }
  const f=r.features;
  if(r.status!=='READY'||!['KOSPI','KOSDAQ'].includes(r.market)||!f||!keys.every(k=>Number.isFinite(f[k]))||!['p20','p120','peer_rs'].every(k=>f[k]>=0&&f[k]<=1)||f.atr_pct<=0||f.vr<=0)throw Error('features');
  const score=[f.vr>=1.1,f.atr_pct<=.04,f.peer_rs>=.7,f.dist_atr>=0&&f.dist_atr<=1.5].filter(Boolean).length;
  if(r.score!==score||r.selected_pps!==(f.p120>1/3&&f.p120<=2/3&&f.p20>2/3&&f.peer_rs>=.7)||r.core_pps!==(f.p120>=.9&&score>=3))throw Error('flags');
 }
 if(!lanes.slice(0,3).every(k=>s[k].every(c=>seen.has(c))))throw Error('coverage');
 return p;
}
async function parseReceipt(raw,cryptoImpl){
 if(typeof raw!=='string'||raw.length>8000000||!cryptoImpl?.subtle)throw Error('file');
 // Python canonical JSON is hashed as original UTF-8 bytes, not JS-reformatted floats.
 const match=/^\{"payload":(\{[\s\S]*\}),"sha256":"([0-9a-f]{64})"\}$/.exec(raw.trim());
 if(!match)throw Error('format');
 const hash=Array.from(new Uint8Array(await cryptoImpl.subtle.digest('SHA-256',new TextEncoder().encode(match[1]))),b=>b.toString(16).padStart(2,'0')).join('');
 if(hash!==match[2])throw Error('digest');
 return validate(JSON.parse(match[1]));
}
function filterRows(p,query,lane,only){
 const q=String(query||'').trim().toUpperCase().replace(/\.K[SQ]$/,'');
 return p.records.filter(r=>(!q||r.code===q)&&(lane==='all'||r.lanes.includes(lane))&&(!only||(lane==='core_eligible_scope'?r.core_pps===true:lane==='all'?(r.lanes.includes('core_eligible_scope')&&r.core_pps===true)||(r.lanes.some(k=>k!=='core_eligible_scope')&&r.selected_pps===true):r.selected_pps===true)));
}
if(typeof module!=='undefined'&&module.exports)module.exports={validate,parseReceipt,filterRows,params};
if(typeof document==='undefined')return;
const $=id=>document.getElementById(id),file=$('ppsResearchFile'),status=$('ppsResearchStatus'),rows=$('ppsResearchRows'),code=$('ppsResearchCode'),lane=$('ppsResearchLane'),only=$('ppsResearchOnly');
if(!file||!status||!rows||!code||!lane||!only)return;
let report=null,ticket=0;
const pct=v=>(100*v).toFixed(2)+'%';
function render(){
 rows.replaceChildren();if(!report)return;
 const hits=filterRows(report,code.value,lane.value,only.checked);
 const p=document.createElement('p');p.textContent='조회 '+hits.length+'건 / 연구 범위 '+report.records.length+'건';rows.append(p);
 if(!hits.length){const m=document.createElement('p');m.textContent='선택 조건에 기록 없음 · 전체 시장 무신호 또는 현재 매수 판단으로 해석하지 않습니다.';rows.append(m);return;}
 for(const r of hits.slice(0,40)){
  const d=document.createElement('details'),s=document.createElement('summary');
  s.textContent=r.code+' · '+(r.market||'시장 미확인')+' · '+r.lanes.map(k=>names[k]).join(' / ');
  d.append(s);
  const add=t=>{const p=document.createElement('p');p.textContent=t;d.append(p);};
  if(r.status==='UNAVAILABLE')add('PPS 지표 미확인 · 미충족과 구분');
  else{
   const f=r.features;
   if(r.lanes.some(k=>k!=='core_eligible_scope'))add('선별형 PPS '+(r.selected_pps?'충족':'미충족')+' · 120일 '+pct(f.p120)+' · 20일 '+pct(f.p20)+' · 상대강도 백분위 '+pct(f.peer_rs));
   if(r.lanes.includes('core_eligible_scope'))add('5-Core 별도 PPS '+(r.core_pps?'충족':'미충족')+' · 보조 조건 '+r.score+'/4');
   add('ATR '+pct(f.atr_pct)+' · 거래량 비율 '+f.vr.toFixed(2)+'배 · EMA 거리 '+f.dist_atr.toFixed(2)+' ATR');
  }
  add('기준일 '+report.decision_day+' · 진입 가정일 '+report.entry_day+' · 실전 판단 미반영');
  rows.append(d);
 }
 if(hits.length>40){const p=document.createElement('p');p.textContent='처음 40건 표시 · 종목코드로 검색하세요.';rows.append(p);}
}
for(const e of [code,lane,only])e.addEventListener(e===code?'input':'change',render);
$('ppsResearchSelected')?.addEventListener('click',()=>{code.value=String($('symbolInput')?.value||'').trim();render();});
file.addEventListener('change',async()=>{
 const current=++ticket;report=null;rows.replaceChildren();status.textContent='파일 선택 대기';
 const f=file.files[0];if(!f)return;
 status.textContent='파일 검사 중';
 try{
  if(f.size>8000000)throw Error('size');
  const p=await parseReceipt(await f.text(),globalThis.crypto);if(current!==ticket)return;
  report=p;status.textContent='기준일 '+p.decision_day+' · 파일 내용 해시 확인 · 외부 기록 시각 미검증 · 현재 신호 아님';render();
 }catch{if(current===ticket)status.textContent='파일 형식·해시·조건 검증 실패 · 연구 신호 표시 안 함';}
});
})();
