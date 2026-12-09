/* Local, untrusted research report viewer. No uploads, storage or provider calls. */
'use strict';
(()=>{
const labels={breakout_next_open:'돌파 상승 · 시가',breakout_limit_half_atr:'돌파 상승 · ATR 지정가',side_release_next_open:'횡보장 탈출 · 시가'};
const ids=Object.keys(labels),states=['NO_OBSERVATION_BATCHES','COMPLETE_RESEARCH','INCOMPLETE_RESEARCH','PAPER_REPORT_BLOCKED'];
const regimes={A:'상승장',D:'하락장',S:'횡보장',V:'고변동성',U:'미분류'};
const regimeIds=Object.keys(regimes);
function sameKeys(value,keys){return value&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join() === [...keys].sort().join();}
function validateRegimes(r){
 if(r.regime_attribution===undefined&&r.regime_basis===undefined)return null;
 if(r.regime_basis!=='FROZEN_OBSERVATION_TIME_SELECTED_PNL_NOT_REGIME_RETURN'||!sameKeys(r.regime_attribution,ids))throw Error('REGIME_SCOPE');
 const out={},counts=['filled','wins','no_fill','no_fill_rounded','no_budget'];
 for(const id of ids){
  const data=r.regime_attribution[id],a=r.arms[id];if(!sameKeys(data,regimeIds))throw Error('REGIME_KEYS');
  const totals={filled:0,wins:0,no_fill:0,no_fill_rounded:0,no_budget:0,pnl_krw:0,fees_krw:0};out[id]={};
  for(const k of regimeIds){
   const v=data[k];if(!v||typeof v!=='object')throw Error('REGIME_VALUE');
   for(const n of ['selected',...counts])if(!Number.isSafeInteger(v[n])||v[n]<0||v[n]>5*a.rounds)throw Error('REGIME_COUNT');
   if(v.wins>v.filled||v.selected!==v.filled+v.no_fill+v.no_fill_rounded+v.no_budget)throw Error('REGIME_COUNT');
   if(!Number.isSafeInteger(v.pnl_krw)||Math.abs(v.pnl_krw)>1e12||!Number.isSafeInteger(v.fees_krw)||v.fees_krw<0||v.fees_krw>1e12)throw Error('REGIME_MONEY');
   if(v.filled===0?(v.win_pct!==null||v.pnl_krw!==0||v.fees_krw!==0):(!Number.isFinite(v.win_pct)||Math.abs(v.win_pct-100*v.wins/v.filled)>1e-7))throw Error('REGIME_METRIC');
   for(const n of Object.keys(totals))totals[n]+=v[n];
   out[id][k]={selected:v.selected,filled:v.filled,wins:v.wins,pnl_krw:v.pnl_krw,fees_krw:v.fees_krw,win_pct:v.win_pct};
  }
  if(counts.some(n=>totals[n]!==a[n])||totals.pnl_krw!==a.cash-r.initial_capital||totals.fees_krw!==a.fees)throw Error('REGIME_RECONCILE');
 }
 return out;
}
function validate(raw){
 const r=raw?.paper_league??raw;
 if(!r||!states.includes(r.state)||r.virtual_only!==true||r.orders_enabled!==false||r.ranking_authorized!==false||r.independent_performance_verified!==false||r.signal_authorized!==false||r.db_write!==false||r.provider_calls!==0||r.initial_capital!==10000000||!Number.isInteger(r.observed_batches)||r.observed_batches<0||r.observed_batches>60)throw Error('SCOPE');
 if(!Array.isArray(r.comparison_order)||r.comparison_order.length!==0)throw Error('RANK');
 if(r.state==='PAPER_REPORT_BLOCKED')return {state:r.state,observed_batches:r.observed_batches,arms:{}};
 if(!r.arms||Object.keys(r.arms).sort().join()!==[...ids].sort().join())throw Error('ARMS');
 const out={state:r.state,observed_batches:r.observed_batches,arms:{}};
 for(const id of ids){
  const a=r.arms[id];if(!a||!Number.isSafeInteger(a.cash)||a.cash<0||a.cash>1e12)throw Error('CASH');
  for(const k of ['rounds','filled','wins','fees','no_fill','no_fill_rounded','no_budget'])if(!Number.isSafeInteger(a[k])||a[k]<0)throw Error('COUNT');
  if(a.rounds>r.observed_batches||a.filled>5*a.rounds||a.wins>a.filled||a.no_fill+a.no_fill_rounded+a.no_budget+a.filled>5*a.rounds)throw Error('COUNT');
  const eq=(x,y)=>Number.isFinite(x)&&Math.abs(x-y)<=1e-7;
  if(a.rounds===0){if(a.net_pct!==null||a.win_pct!==null||a.round_end_mdd_pct!==null||a.cash!==10000000||a.fees!==0)throw Error('UNOBSERVED');}
  else if(!eq(a.net_pct,100*(a.cash/10000000-1))||!Number.isFinite(a.round_end_mdd_pct)||a.round_end_mdd_pct>0||a.round_end_mdd_pct< -100||(a.filled?!eq(a.win_pct,100*a.wins/a.filled):a.win_pct!==null))throw Error('METRICS');
  if(r.state==='NO_OBSERVATION_BATCHES'&&(r.observed_batches!==0||a.rounds!==0))throw Error('STATE');
  if(r.state==='COMPLETE_RESEARCH'&&(!r.observed_batches||a.rounds!==r.observed_batches))throw Error('STATE');
  out.arms[id]={cash:a.cash,rounds:a.rounds,filled:a.filled,wins:a.wins,fees:a.fees,net_pct:a.net_pct,win_pct:a.win_pct,round_end_mdd_pct:a.round_end_mdd_pct};
 }
 out.regime_attribution=validateRegimes(r);
 return out;
}
if(typeof module!=='undefined'&&module.exports){module.exports={validate};return;}
const $=id=>document.getElementById(id),el=$('paperLeagueCards');if(!el)return;
const pct=x=>x==null?'—':x.toFixed(2)+'%';let generation=0,serverSource=false;
function render(r){
 el.replaceChildren();
 for(const id of ids){
  const a=r?.arms[id],card=document.createElement('article');card.className='paper-league-card';
  const title=document.createElement('h3');title.textContent=labels[id];card.append(title);
  for(const [k,v] of [['가상 자산',a?a.cash.toLocaleString('ko-KR')+'원':'—'],['수익률',pct(a?.net_pct)],['승률',pct(a?.win_pct)],['라운드 종료 낙폭',pct(a?.round_end_mdd_pct)],['체결 / 완료 라운드',a?a.filled+' / '+a.rounds:'—']]){
   const p=document.createElement('p');p.textContent=k+' · '+v;card.append(p);
  }el.append(card);
 }
 const regimeEl=$('paperLeagueRegimes');if(regimeEl){
  regimeEl.replaceChildren();
  if(!r?.regime_attribution){regimeEl.hidden=true;}
  else{
   regimeEl.hidden=false;
   for(const id of ids){
    const group=document.createElement('article');group.className='paper-league-card';
    const h=document.createElement('h3');h.textContent=labels[id];group.append(h);
    for(const key of regimeIds){
     const v=r.regime_attribution[id][key],line=document.createElement('p');
     line.textContent=regimes[key]+' · '+(v.selected===0?'정산 표본 없음':('선택 '+v.selected+' / 체결 '+v.filled+' · 승률 '+pct(v.win_pct)+' · 손익 '+(v.filled?v.pnl_krw.toLocaleString('ko-KR')+'원':'—')+' · 비용 '+v.fees_krw.toLocaleString('ko-KR')+'원'));
     group.append(line);
    }regimeEl.append(group);
   }
  }
 }
 $('paperLeagueRounds').textContent=r?'가져온 관측 배치 '+r.observed_batches+'건 · 순위 산정 없음':'';
}
function clear(){generation++;serverSource=false;$('paperLeagueFile').value='';$('paperLeagueStatus').textContent='관측 자료 미연결 · 성과 없음';render(null);}
$('paperLeagueClear').onclick=clear;
$('paperLeagueFile').onchange=async e=>{
 const file=e.target.files?.[0],id=++generation;serverSource=false;render(null);
 if(!file||file.size>262144){$('paperLeagueStatus').textContent='파일 크기 또는 형식을 확인하세요.';return;}
 try{const r=validate(JSON.parse(await file.text()));if(id!==generation)return;render(r);
 $('paperLeagueStatus').textContent='사용자 제공 파일 · 출처 미검증 · '+({NO_OBSERVATION_BATCHES:'미관측',COMPLETE_RESEARCH:'연구 라운드 완료',INCOMPLETE_RESEARCH:'불완전 연구',PAPER_REPORT_BLOCKED:'보고 차단'}[r.state]);
 }catch{if(id===generation)$('paperLeagueStatus').textContent='성적표 검증 실패 · 성과 표시 안 함';}
};
window.addEventListener('nova-paper-scorecard-clear',()=>{
 if(serverSource)clear();
 const status=$('paperLeagueSyncStatus');if(status)status.textContent='소유자 연결 후 조회 가능';
});
window.addEventListener('nova-paper-scorecard',event=>{
 const status=$('paperLeagueSyncStatus');if(!status)return;
 generation++;serverSource=false;render(null);
 try{
  const d=event.detail;
  if(d?.state!=='ARTIFACT_READY'||!Number.isSafeInteger(d.workflow_run_id)||d.workflow_run_id<=0||!Number.isSafeInteger(d.artifact_id)||d.artifact_id<=0)throw Error('SOURCE');
  const r=validate(d);$('paperLeagueFile').value='';render(r);serverSource=true;
  $('paperLeagueStatus').textContent='서버 조회 연구 결과 · 독립 투자 성과 미검증 · '+({NO_OBSERVATION_BATCHES:'미관측',COMPLETE_RESEARCH:'연구 라운드 완료',INCOMPLETE_RESEARCH:'불완전 연구',PAPER_REPORT_BLOCKED:'보고 차단'}[r.state]);
  status.textContent='조회 완료 · 연구 실행 '+d.workflow_run_id+' · 수동 갱신 기준';
 }catch{status.textContent='서버 성적표 검증 실패';$('paperLeagueStatus').textContent='성과 표시 안 함';}
});
window.addEventListener('pagehide',clear);render(null);
})();
