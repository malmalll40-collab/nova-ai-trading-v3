/* Local, untrusted research report viewer. No uploads, storage or provider calls. */
'use strict';
(()=>{
const labels={breakout_next_open:'돌파 상승 · 시가',breakout_limit_half_atr:'돌파 상승 · ATR 지정가',side_release_next_open:'횡보장 탈출 · 시가'};
const ids=Object.keys(labels),states=['NO_OBSERVATION_BATCHES','COMPLETE_RESEARCH','INCOMPLETE_RESEARCH','PAPER_REPORT_BLOCKED'];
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
 return out;
}
if(typeof module!=='undefined'&&module.exports){module.exports={validate};return;}
const $=id=>document.getElementById(id),el=$('paperLeagueCards');if(!el)return;
const pct=x=>x==null?'—':x.toFixed(2)+'%';let generation=0;
function render(r){
 el.replaceChildren();
 for(const id of ids){
  const a=r?.arms[id],card=document.createElement('article');card.className='paper-league-card';
  const title=document.createElement('h3');title.textContent=labels[id];card.append(title);
  for(const [k,v] of [['가상 자산',a?a.cash.toLocaleString('ko-KR')+'원':'—'],['수익률',pct(a?.net_pct)],['승률',pct(a?.win_pct)],['라운드 종료 낙폭',pct(a?.round_end_mdd_pct)],['체결 / 완료 라운드',a?a.filled+' / '+a.rounds:'—']]){
   const p=document.createElement('p');p.textContent=k+' · '+v;card.append(p);
  }el.append(card);
 }
 $('paperLeagueRounds').textContent=r?'가져온 관측 배치 '+r.observed_batches+'건 · 순위 산정 없음':'';
}
function clear(){generation++;$('paperLeagueFile').value='';$('paperLeagueStatus').textContent='관측 자료 미연결 · 성과 없음';render(null);}
$('paperLeagueClear').onclick=clear;
$('paperLeagueFile').onchange=async e=>{
 const file=e.target.files?.[0],id=++generation;render(null);
 if(!file||file.size>262144){$('paperLeagueStatus').textContent='파일 크기 또는 형식을 확인하세요.';return;}
 try{const r=validate(JSON.parse(await file.text()));if(id!==generation)return;render(r);
 $('paperLeagueStatus').textContent='사용자 제공 파일 · 출처 미검증 · '+({NO_OBSERVATION_BATCHES:'미관측',COMPLETE_RESEARCH:'연구 라운드 완료',INCOMPLETE_RESEARCH:'불완전 연구',PAPER_REPORT_BLOCKED:'보고 차단'}[r.state]);
 }catch{if(id===generation)$('paperLeagueStatus').textContent='성적표 검증 실패 · 성과 표시 안 함';}
};
window.addEventListener('pagehide',clear);render(null);
})();
