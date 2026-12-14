/* Local research status viewer; never authorizes, uploads or stores a strategy. */
'use strict';
(()=>{
const arms={breakout_next_open:'돌파 · 시가',breakout_limit_half_atr:'돌파 · ATR 지정가',side_release_next_open:'횡보 돌파 · 시가'};
const ids=Object.keys(arms),hash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const count=(x,max)=>Number.isInteger(x)&&x>=0&&x<=max;
const num=(x,min,max)=>typeof x==='number'&&Number.isFinite(x)&&x>=min&&x<=max;
const object=x=>x&&typeof x==='object'&&!Array.isArray(x);
const same=(x,keys)=>object(x)&&Object.keys(x).sort().join()===keys.slice().sort().join();
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const pct=x=>x===null||x===undefined?'—':x.toFixed(2)+'%';
const fbStates={COLLECTING:'표본 수집 중',DISCOVERY_REVIEW_ONLY:'개선 후보 연구',DATA_QUALITY_HOLD:'자료 누락 · 보류',SOURCE_BLOCKED:'원본 분석 차단',FEEDBACK_BLOCKED:'보고서 검증 차단'};
const rgStates={REGISTRY_DISABLED:'등록 비활성',REGISTRY_REVIEW_ONLY:'등록 전략 연구 검토',REGISTRY_BLOCKED_OR_UNCERTAIN:'등록 차단 또는 저장 결과 미확인'};
const shadowStates={SHADOW_COLLECTING:'미래 표본 수집',SHADOW_DATA_QUALITY_HOLD:'자료 품질 보류',SHADOW_MATURE_COVERAGE_HOLD:'필수 회차 누락',SHADOW_BLOCKED:'검증 차단',SHADOW_GATE_FAILED:'고정 검증 기준 미달',SHADOW_ROLLBACK_RECOMMENDED:'기존 연구 전략 복귀 권고',SHADOW_MONITORING:'검증 후 감시',SHADOW_REVIEW_READY:'연구 검토 준비'};
const proposalLabels={COMPARE_EXISTING_CHALLENGER:'기존 후보 비교',TEST_RISK_REDUCTION:'가상 배분 축소 검증',REVIEW_REGIME_RULES:'시장 국면 전략 재검토'};
function require(ok){if(!ok)throw Error('REPORT_SCOPE');}
function scope(x){require(object(x)&&x.virtual_only===true&&x.orders_enabled===false&&x.signal_authorized===false&&x.auto_apply===false&&x.adoption==='HOLD'&&x.independent_performance_verified===false&&x.production_mutation===false&&x.provider_calls===0);}
function feedback(x){
 scope(x);require(Object.hasOwn(fbStates,x.state)&&hash(x.policy_sha256)&&x.db_write===false&&Array.isArray(x.proposals)&&x.proposals.length<=3);
 const lines=[],cards=[];
 if(x.state==='SOURCE_BLOCKED'||x.state==='FEEDBACK_BLOCKED'){require(x.proposals.length===0);return {type:'feedback',status:fbStates[x.state],lines,cards};}
 require(['settled_rounds','pending_rounds','missing_rounds','blocked_rounds'].every(k=>count(x[k],60))&&x.settled_rounds+x.pending_rounds+x.missing_rounds+x.blocked_rounds<=60&&same(x.diagnostics,ids));
 lines.push('완료 '+x.settled_rounds+' / 대기 '+x.pending_rounds+' / 누락 '+x.missing_rounds+' / 차단 '+x.blocked_rounds+' 회차');
 for(const id of ids){
  const a=x.diagnostics[id],n=x.settled_rounds;require(object(a)&&count(a.fills,n*5)&&count(a.unfilled,n*5)&&a.fills+a.unfilled<=5*n&&count(a.negative_rounds,n)&&a.cause_verified===false);
  require(n?num(a.mean_round_return_pct,-100,1e7)&&num(a.fee_drag_per_round_pct,0,1e7)&&num(a.worst_round_daily_mdd_pct,-100,0):a.mean_round_return_pct===null&&a.fee_drag_per_round_pct===null&&a.worst_round_daily_mdd_pct===null);
  require(a.fills?num(a.win_pct,0,100):a.win_pct===null);
  require(a.fills+a.unfilled?num(a.unfilled_pct,0,100):a.unfilled_pct===null);
  cards.push({title:arms[id],lines:['체결 '+a.fills+' / 미체결 '+a.unfilled,'회차 평균 수익률 '+pct(a.mean_round_return_pct),'승률 '+pct(a.win_pct),'수수료 부담 '+pct(a.fee_drag_per_round_pct),'최악 회차 일별 평가 낙폭 '+pct(a.worst_round_daily_mdd_pct),'손실 회차 '+a.negative_rounds]});
 }
 require(x.state==='DISCOVERY_REVIEW_ONLY'||x.proposals.length===0);
 const seen=new Set();
 for(const p of x.proposals){
  require(object(p)&&Object.hasOwn(proposalLabels,p.kind)&&Object.hasOwn(arms,p.arm)&&hash(p.proposal_sha256)&&hash(p.source_report_sha256)&&hash(p.policy_sha256)&&p.policy_sha256===x.policy_sha256&&p.source_report_sha256===x.source_report_sha256&&day(p.discovery_through)&&p.future_validation_required===true&&p.signal_authorized===false&&p.orders_enabled===false&&p.adoption==='HOLD'&&!seen.has(p.proposal_sha256));
  seen.add(p.proposal_sha256);
  cards.push({title:proposalLabels[p.kind],lines:[arms[p.arm],'과거 연구 종료 '+p.discovery_through,'신규 미래 검증 필요 · 운영 미적용']});
 }
 lines.push('개선 후보 '+x.proposals.length+'개 · 원인 인과관계 미검증');
 return {type:'feedback',status:fbStates[x.state],lines,cards};
}
function registry(x){
 scope(x);require(Object.hasOwn(rgStates,x.state));
 const lines=[],cards=[];
 if(x.state!=='REGISTRY_REVIEW_ONLY')return {type:'registry',status:rgStates[x.state],lines,cards};
 require(typeof x.db_write==='boolean'&&count(x.registered,2)&&count(x.registered_total,2)&&x.registered<=x.registered_total&&Array.isArray(x.reviews)&&x.reviews.length===x.registered_total&&Object.hasOwn(fbStates,x.feedback_state));
 const seen=new Set();lines.push('등록 '+x.registered_total+'개 · 신규 '+x.registered+'개','연구 상태: '+fbStates[x.feedback_state]);
 for(const q of x.reviews){
  require(object(q)&&ids.slice(1).includes(q.challenger)&&!seen.has(q.challenger)&&hash(q.freeze_sha256)&&q.registry_readback_verified===true&&typeof q.stored_at==='string'&&q.stored_at.length<=40&&Number.isFinite(Date.parse(q.stored_at)));
  seen.add(q.challenger);
  const g=q.shadow_guard;scope(g);
  require(hash(g.policy_sha256)&&Object.hasOwn(shadowStates,g.state)&&g.production_policy_unchanged===true&&g.db_write===false&&g.shadow_execution_authorized===false&&typeof g.fallback_required==='boolean');
  const msg=[shadowStates[g.state],'저장 시각 '+q.stored_at,'운영 적용 보류'];
  if(g.future_settled_rounds!==undefined){require(count(g.future_settled_rounds,60));msg.push('미래 완료 '+g.future_settled_rounds+'회 / 고정 평가 30회');}
  if(g.gate_metrics!==undefined){
   const m=g.gate_metrics;require(object(m)&&m.rounds===30&&count(m.baseline_fills,150)&&count(m.challenger_fills,150)&&num(m.mean_difference_pp,-1e7,1e7)&&num(m.descriptive_lower_pp,-1e7,1e7)&&num(m.challenger_mean_return_pct,-100,1e7)&&num(m.baseline_worst_daily_mark_mdd_pct,-100,0)&&num(m.challenger_worst_daily_mark_mdd_pct,-100,0)&&m.inference_authorized===false&&day(g.gate_last_entry_day));
   msg.push('고정 평가 상대 수익률 '+m.mean_difference_pp.toFixed(2)+'%p','기술적 하한 '+m.descriptive_lower_pp.toFixed(2)+'%p','개선 전략 평균 '+pct(m.challenger_mean_return_pct),'개선 전략 최악 낙폭 '+pct(m.challenger_worst_daily_mark_mdd_pct));
  }
  if(g.monitoring_rounds!==undefined){require(count(g.monitoring_rounds,60));msg.push('후속 감시 '+g.monitoring_rounds+'회');}
  if(g.breaches!==undefined){require(Array.isArray(g.breaches)&&g.breaches.length<=120&&g.breaches.every(b=>object(b)&&day(b.day)&&['SEVERE_DRAWDOWN','RELATIVE_PERFORMANCE_LOSS'].includes(b.reason)));msg.push('성능 경보 '+g.breaches.length+'건');}
  if(g.fallback_required)msg.push('기존 연구 전략 유지 권고 · 실제 복구 수행 아님');
  cards.push({title:arms[q.challenger],lines:msg});
 }
 return {type:'registry',status:rgStates[x.state],lines,cards};
}
const exitStates={AUDIT_DISABLED:'청산 연구 비활성',EXIT_RESEARCH_REPORT_ONLY:'가상 청산 기록 연구',NO_ENTRY_RECORDS:'진입 기록 없음'};
const riskStates={VARIANT_DISABLED:'위험관리 연구 비활성',VARIANT_COLLECTING:'비교 표본 수집 중',VARIANT_DISCOVERY_REVIEW_ONLY:'개선 후보 연구',VARIANT_DATA_QUALITY_HOLD:'자료 품질 보류',VARIANT_SOURCE_BLOCKED:'원본 연구 차단'};
const riskNames={half_slot:'종목당 투자금 절반',up_side_only:'상승·횡보장 선별',regime_bracket:'시장 국면별 ATR',half_slot_regime_bracket:'복합 위험관리'};
function reportScope(x){require(object(x)&&x.virtual_only===true&&x.orders_enabled===false&&x.db_write===false&&x.signal_authorized===false&&x.production_mutation===false&&x.independent_performance_verified===false&&x.actual_fill_verified===false&&x.provider_calls===0);}
function exitReport(x){
 reportScope(x);require(Object.hasOwn(exitStates,x.state)&&x.continuous_monitoring_verified===false);
 const lines=['실제 체결 및 연속 감시 미검증 · 가상 청산 연구'],cards=[];
 if(x.state==='AUDIT_DISABLED')return {type:'exit',status:exitStates[x.state],lines,cards};
 require(count(x.entry_rounds,60)&&count(x.events,3000)&&same(x.arms,ids)&&x.accounting_scope==='CLOSED_POSITIONS_ONLY_NOT_PORTFOLIO_RETURN');
 let events=0;for(const id of ids){const a=x.arms[id],max=x.entry_rounds*5;
 require(object(a)&&['positions','closed','partial_or_pending','without_exit_record'].every(k=>count(a[k],max))&&a.closed+a.partial_or_pending===a.positions&&a.without_exit_record<=a.partial_or_pending&&count(a.events,x.events)&&Number.isSafeInteger(a.closed_pnl_krw)&&Math.abs(a.closed_pnl_krw)<=1e15&&(a.closed>0||a.closed_pnl_krw===0));
 events+=a.events;
 cards.push({title:arms[id],lines:['진입 '+a.positions+' / 청산 완료 '+a.closed,'미완료 '+a.partial_or_pending+' / 청산 기록 없음 '+a.without_exit_record,'청산 이벤트 '+a.events+'건','완료 포지션 손익 '+(a.closed?a.closed_pnl_krw.toLocaleString('ko-KR')+'원':'—')]});}
 require(events===x.events&&(x.state!=='NO_ENTRY_RECORDS'||x.entry_rounds===0));lines.push('진입 '+x.entry_rounds+'회 · 청산 이벤트 '+events+'건','전체 포트폴리오 수익률 아님');
 return {type:'exit',status:exitStates[x.state],lines,cards};
}
function riskReport(x){
 reportScope(x);require(Object.hasOwn(riskStates,x.state)&&hash(x.policy_sha256)&&x.auto_apply===false&&x.adoption==='HOLD');
 const n=x.settled_rounds??0,metrics=x.metrics??{},lines=['완료 회차 '+n+' · 운영 미적용'],cards=[];
 require(count(n,60)&&object(metrics)&&Object.keys(metrics).every(k=>Object.hasOwn(riskNames,k))&&(!n||same(metrics,Object.keys(riskNames))));
 const proposals=x.proposal_variants??(Array.isArray(x.proposals)?x.proposals.map(p=>p.variant):[]);
 require(Array.isArray(proposals)&&proposals.length<=4&&new Set(proposals).size===proposals.length&&proposals.every(k=>Object.hasOwn(riskNames,k))&&(!proposals.length||x.state==='VARIANT_DISCOVERY_REVIEW_ONLY'));
 for(const [id,a] of Object.entries(metrics)){
 require(object(a)&&['fills','baseline_fills','excluded'].every(k=>count(a[k],n*5))&&count(a.fees_krw,1e15));
 require(['mean_difference_pp','mean_return_pct','worst_daily_mark_mdd_pct','baseline_worst_mdd_pct'].every(k=>n?num(a[k],-1e15,1e15):a[k]===null));
 if(n)require(num(a.worst_daily_mark_mdd_pct,-100,0)&&num(a.baseline_worst_mdd_pct,-100,0));
 cards.push({title:riskNames[id],lines:['가상 체결 '+a.fills+' / 제외 '+a.excluded,'회차 평균 '+pct(a.mean_return_pct),'기준 전략 대비 '+(n?a.mean_difference_pp.toFixed(2)+'%p':'—'),'최악 일별 평가 낙폭 '+pct(a.worst_daily_mark_mdd_pct),proposals.includes(id)?'개선 후보 · 미래 검증 필요':'운영 적용 보류']});
 }
 return {type:'risk',status:riskStates[x.state],lines,cards};
}
function validate(x){if(Object.hasOwn(exitStates,x?.state))return exitReport(x);if(Object.hasOwn(riskStates,x?.state))return riskReport(x);if(Object.hasOwn(fbStates,x?.state))return feedback(x);if(Object.hasOwn(rgStates,x?.state))return registry(x);throw Error('REPORT_TYPE');}
if(typeof module!=='undefined'&&module.exports){module.exports={validate};return;}
const $=id=>document.getElementById(id),file=$('paperEvolutionFile'),status=$('paperEvolutionStatus'),target=$('paperEvolutionCards');
if(!file||!status||!target)return;
let generation=0,pendingRequest=null,serverSource=false;
const syncStatus=$('paperEvolutionSyncStatus');
function clear(){if($('evolutionOwner')){$('evolutionOwner').value='';$('paperEvolutionSync').disabled=true;}generation++;pendingRequest=null;serverSource=false;file.value='';target.replaceChildren();status.textContent='자료 미연결 · 실제 성과 확인 불가';if(syncStatus)syncStatus.textContent='연구 결과 초기화';}
function render(r,source='사용자 제공 자료 · 출처 미검증'){
 target.replaceChildren();
 const summary=document.createElement('article');summary.className='paper-league-card';
 for(const s of r.lines){const p=document.createElement('p');p.textContent=s;summary.append(p);}
 if(r.lines.length)target.append(summary);
 for(const x of r.cards){const a=document.createElement('article');a.className='paper-league-card';const h=document.createElement('h3');h.textContent=x.title;a.append(h);for(const s of x.lines){const p=document.createElement('p');p.textContent=s;a.append(p);}target.append(a);}
 status.textContent=source+' · '+r.status;
}
$('paperEvolutionClear').onclick=clear;
file.onchange=async e=>{
 const id=++generation,f=e.target.files?.[0];pendingRequest=null;serverSource=false;target.replaceChildren();if(syncStatus)syncStatus.textContent='로컬 자료 선택';
 if(!f||f.size>524288){status.textContent='파일 형식 또는 크기 확인 필요';return;}
 try{const r=validate(JSON.parse(await f.text()));if(id===generation)render(r);}
 catch{if(id===generation)status.textContent='연구 보고서 검증 실패 · 표시 차단';}
};
window.addEventListener('nova-paper-evolution-start',e=>{
 const d=e.detail;if(!d||!['feedback','registry','exit','risk'].includes(d.kind)||typeof d.requestId!=='string')return;
 generation++;pendingRequest=d.requestId;serverSource=false;file.value='';target.replaceChildren();
 status.textContent='서버 자료 조회 중';if(syncStatus)syncStatus.textContent='서버 자료 조회 중';
});
window.addEventListener('nova-paper-evolution-result',e=>{
 const d=e.detail;if(!pendingRequest||d?.requestId!==pendingRequest)return;pendingRequest=null;
 try{
  const x=d.data;
  if(x?.state!=='ARTIFACT_READY'){
   if(syncStatus)syncStatus.textContent=({SYNC_DISABLED:'연구 조회 미활성화',SYNC_NOT_CONFIGURED:'서버 조회 인증 필요',NO_RESEARCH_ARTIFACT:'연구 보고서 없음',SYNC_UNAVAILABLE:'서버 연구 조회 실패'})[x?.state]||'조회 실패';
   status.textContent='자료 미연결 · 실제 성과 확인 불가';return;
  }
  require(x.virtual_only===true&&x.orders_enabled===false&&x.db_write===false&&x.independent_performance_verified===false&&Number.isSafeInteger(x.workflow_run_id)&&x.workflow_run_id>0&&Number.isSafeInteger(x.artifact_id)&&x.artifact_id>0);
  const r=validate(x.paper_evolution);require(r.type===d.kind);render(r,'서버 연구 자료 · 독립 투자 성과 미검증');serverSource=true;
  if(syncStatus)syncStatus.textContent='조회 완료 · 연구 실행 '+x.workflow_run_id+' · 수동 조회';
 }catch{target.replaceChildren();status.textContent='서버 연구 자료 검증 실패';if(syncStatus)syncStatus.textContent='자료 표시 차단';}
});
window.addEventListener('nova-paper-evolution-lock',()=>{if(serverSource||pendingRequest)clear();if(syncStatus)syncStatus.textContent='소유자 토큰으로 이 화면에서 바로 조회';});
$('paperEvolutionKind')?.addEventListener('change',clear);
window.addEventListener('pagehide',clear);
})();
