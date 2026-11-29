/* Local-only historical research report; never fetches, writes, or changes BUY. */
(function(){
'use strict';
function validDate(v){
 if(typeof v!=='string'||!/^\d{8}$/.test(v)||v>'20261127'||v<'20231127')return false;
 const d=new Date(v.slice(0,4)+'-'+v.slice(4,6)+'-'+v.slice(6,8)+'T00:00:00Z');
 return !isNaN(d.getTime())&&d.toISOString().slice(0,10).replace(/-/g,'')===v;
}
function validBar(b){
 return !!b&&['open','high','low','close','volume'].every(k=>Number.isFinite(b[k])&&b[k]>0)&&b.low<=Math.min(b.open,b.close)&&b.high>=Math.max(b.open,b.close);
}
function dateMatch(rows,symbol,date,chart,i){
 const m=typeof symbol==='string'&&symbol.match(/^([0-9A-Z]{6})(?:\.(KS|KQ))?$/);
 if(!m||!validDate(date)||chart.partial?.[i]||chart.display_only?.[i])return null;
 const r=rows.find(d=>d.day===date)?.rows.find(x=>x.code===m[1]&&(!m[2]||x.market===(m[2]==='KS'?'KOSPI':'KOSDAQ')));
 return r&&validBar(r.ohlcv)?r:null;
}
function match(rows,symbol,date,chart,i){
 const r=dateMatch(rows,symbol,date,chart,i);if(!r)return null;
 return ['open','high','low','close','volume'].every(k=>Number.isFinite(chart[k]?.[i])&&Math.abs(chart[k][i]-r.ohlcv[k])<=Math.max(1e-6,Math.abs(r.ohlcv[k])*1e-8))?r:null;
}
function summary(rows,symbol,chart,start,end){
 const m=typeof symbol==='string'&&symbol.match(/^([0-9A-Z]{6})(?:\.(KS|KQ))?$/);
 const found=m?rows.flatMap(d=>d.rows.filter(r=>r.code===m[1]&&(!m[2]||r.market===(m[2]==='KS'?'KOSPI':'KOSDAQ'))).map(r=>({day:d.day,row:r}))):[];
 const dates=new Set(chart.dates.slice(start,end).map(t=>String(t).slice(0,10).replace(/-/g,'')));
 const visible=found.filter(r=>dates.has(r.day));
 return {total:found.length,inRange:visible.length,withBar:visible.filter(r=>validBar(r.row.ohlcv)).length};
}
function validate(r){
 if(!r||r.schema!=='nova-atr-first-historical-v1'||r.cutoff!=='20261127'||r.research_only!==true||r.orders_enabled!==false||r.calendar_verified!==false||r.inventory_verified!==false||!Array.isArray(r.days)||!r.days.length||r.days.length>731)throw Error('schema');
 let last='';
 for(const d of r.days){
  if(!d||!validDate(d.day)||d.day<=last||!Number.isInteger(d.scope_count)||d.scope_count<1||d.scope_count>300||!Number.isInteger(d.core_count)||d.core_count<0||d.core_count>d.scope_count||!Number.isInteger(d.qualified_count)||d.qualified_count<0||d.qualified_count>d.core_count||!Array.isArray(d.rows)||d.rows.length!==Math.min(2,d.qualified_count))throw Error('day');
  let rank=0;const codes=new Set();
  for(const x of d.rows){
   if(!x||typeof x.code!=='string'||! /^[0-9A-Z]{6}$/.test(x.code)||codes.has(x.code)||!['KOSPI','KOSDAQ'].includes(x.market)||typeof x.atr_pct!=='number'||!Number.isFinite(x.atr_pct)||x.atr_pct<=0||x.atr_pct>4.000000001||!Number.isInteger(x.liquidity_rank)||x.liquidity_rank<=rank||x.liquidity_rank>d.scope_count)throw Error('row');
   if(x.ohlcv!==undefined&&!validBar(x.ohlcv))throw Error('ohlcv');
   rank=x.liquidity_rank;codes.add(x.code);
  }
  last=d.day;
 }
 if(last!==r.cutoff)throw Error('cutoff');
 return r.days;
}
if(typeof module!=='undefined'&&module.exports)module.exports={validate,match,summary,dateMatch};
if(typeof document==='undefined')return;
const file=document.getElementById('atrResearchFile'),day=document.getElementById('atrResearchDate'),code=document.getElementById('atrResearchCode'),status=document.getElementById('atrResearchStatus'),rows=document.getElementById('atrResearchRows');
if(!file||!day||!code||!status||!rows)return;
let data=[],ticket=0;
const chartFile=document.getElementById('atrChartFile'),chartStatus=document.getElementById('atrChartStatus');
window.NOVAATRResearch={match:(symbol,date,chart,i)=>match(data,symbol,date,chart,i),dateMatch:(symbol,date,chart,i)=>dateMatch(data,symbol,date,chart,i),loaded:()=>data.length>0,summary:(symbol,chart,start,end)=>summary(data,symbol,chart,start,end)};
function refreshChart(){
 if(chartStatus)chartStatus.textContent=data.length?'연구 파일 확인 · OHLCV 일치 완료 일봉만 표시':'차트용 파일 선택 대기 · 일봉 OHLCV 일치 시만 표시';
 window.NOVACandles?.render();
}
const fmt=d=>d.slice(0,4)+'-'+d.slice(4,6)+'-'+d.slice(6,8);
function render(){
 rows.replaceChildren();
 const d=data.find(x=>x.day===day.value);if(!d)return;
 const summary=document.createElement('p');summary.textContent=fmt(d.day)+' · 분석 범위 '+d.scope_count+'종목 · 5-Core '+d.core_count+'건 · 저변동성 조건 '+d.qualified_count+'건 · 최종 '+d.rows.length+'건';rows.append(summary);
 const q=code.value.trim().toUpperCase(),hits=d.rows.filter(x=>!q||x.code.includes(q));
 if(!hits.length){const p=document.createElement('p');p.textContent=d.rows.length?'선택일에 일치하는 최종 신호 없음':'선택일 최종 연구 신호 0건';rows.append(p);return;}
 for(const x of hits){const p=document.createElement('p');p.textContent=x.code+' · '+x.market+' · ATR '+x.atr_pct.toFixed(2)+'% · 거래대금 순위 '+x.liquidity_rank+'위 · 연구 후보';rows.append(p);}
}
day.addEventListener('change',render);code.addEventListener('input',render);
async function load(event){
 const current=++ticket;data=[];rows.replaceChildren();day.replaceChildren();day.disabled=true;code.disabled=true;code.value='';
 refreshChart();const f=event.target.files[0];if(!f){status.textContent='파일 선택 대기';return;}
 status.textContent='파일 검사 중';if(chartStatus)chartStatus.textContent='차트용 파일 검사 중';
 try{
  if(f.size>2000000)throw Error('size');
  const parsed=validate(JSON.parse(await f.text()));if(current!==ticket)return;
  data=parsed;refreshChart();
  for(const d of [...data].reverse()){const o=document.createElement('option');o.value=d.day;o.textContent=fmt(d.day);day.append(o);}
  day.disabled=false;code.disabled=false;status.textContent='파일 형식 확인 완료 · '+data.length+'개 계산 날짜 · 출처의 독립 검증은 아님';render();
 }catch(e){if(current===ticket){data=[];refreshChart();status.textContent='파일 형식 또는 범위 오류: 연구 신호를 표시하지 않습니다.';if(chartStatus)chartStatus.textContent=status.textContent;}}
}
file.addEventListener('change',load);chartFile?.addEventListener('change',load);
document.getElementById('atrChartOverlay')?.addEventListener('change',refreshChart);
})();
