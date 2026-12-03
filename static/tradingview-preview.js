/* Optional read-only snapshot chart. Default NOVA chart and all signal calculations stay intact. */
(function(){
 'use strict';
 const get=id=>document.getElementById(id);
 const vendor='/static/vendor/lightweight-charts-5.0.9/lightweight-charts.standalone.production.js';
 let chart=null,epoch=0,loading=null;
 function ensureLibrary(){
   if(window.LightweightCharts?.createChart)return Promise.resolve(window.LightweightCharts);
   if(loading)return loading;
   loading=new Promise((resolve,reject)=>{
     const s=document.createElement('script');s.src=vendor;s.async=true;
     const timer=setTimeout(()=>fail('차트 라이브러리 조회 시간 초과'),12000);
     function fail(m){clearTimeout(timer);s.remove();loading=null;reject(Error(m));}
     s.onerror=()=>fail('차트 라이브러리를 불러오지 못했습니다.');
     s.onload=()=>{clearTimeout(timer);if(window.LightweightCharts?.createChart)resolve(window.LightweightCharts);else fail('차트 라이브러리 확인 실패');};
     document.head.append(s);
   });
   return loading;
 }
 function dispose(){if(chart){chart.remove();chart=null;}}
 function close(){epoch++;dispose();const d=get('tvCompareDialog');if(d?.open)d.close();}
 function kst(t){
   if(typeof t==='number')return new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(t*1000));
   if(typeof t==='string')return t;
   return [t.year,t.month,t.day].map((n,i)=>i?String(n).padStart(2,'0'):n).join('-');
 }
 async function open(snapshot){
   const d=get('tvCompareDialog'),host=get('tvCompareChart'),status=get('tvCompareStatus'),details=get('tvCompareDetails');
   if(!d||!host||!status||!details)return;
   close();const ticket=++epoch;host.replaceChildren();details.textContent='';
   status.dataset.state='loading';status.textContent='차트 준비 중…';d.showModal();
   try{
     if(!snapshot||!window.NOVAChartAdapter)throw Error('먼저 NOVA 가격차트를 조회하세요.');
     const data=window.NOVAChartAdapter.project(snapshot.chart,snapshot.period);
     const L=await ensureLibrary();
     if(ticket!==epoch||!d.open)return;
     const t0=performance.now();
     chart=L.createChart(host,{autoSize:true,layout:{background:{type:'solid',color:'#151b26'},textColor:'#bac5d5',attributionLogo:true},grid:{vertLines:{color:'#273142'},horzLines:{color:'#273142'}},timeScale:{timeVisible:snapshot.period.endsWith('분'),tickMarkFormatter:t=>typeof t==='number'?kst(t):null},localization:{timeFormatter:kst}});
     const candles=chart.addSeries(L.CandlestickSeries,{upColor:'#f26369',downColor:'#5d9eec',wickUpColor:'#f26369',wickDownColor:'#5d9eec',borderVisible:false});
     const volume=chart.addSeries(L.HistogramSeries,{priceScaleId:'volume',priceFormat:{type:'volume'},lastValueVisible:false,priceLineVisible:false});
     chart.priceScale('volume').applyOptions({scaleMargins:{top:.8,bottom:0}});
     candles.priceScale().applyOptions({scaleMargins:{top:.08,bottom:.23}});
     candles.setData(data.candles);volume.setData(data.volume);
     for(const [rows,color] of [[data.ema20,'#e8bc71'],[data.ema50,'#8ec6f4']])if(rows.length){const s=chart.addSeries(L.LineSeries,{color,lineWidth:1,priceLineVisible:false,lastValueVisible:false});s.setData(rows);}
     L.createSeriesMarkers(candles,data.markers);
     chart.timeScale().fitContent();
     chart.subscribeCrosshairMove(p=>{const b=p.seriesData.get(candles);details.textContent=b?'시가 '+b.open+' · 고가 '+b.high+' · 저가 '+b.low+' · 종가 '+b.close:'십자선으로 가격 확인';});
     get('tvCompareFit').onclick=()=>chart?.timeScale().fitContent();
     status.dataset.state='ready';
     status.textContent=(snapshot.example?'가상 예시 · ':snapshot.symbol+' · ')+snapshot.period+' · '+data.candles.length+'봉 · 조회 시점 스냅샷 · 데이터 전달 '+(performance.now()-t0).toFixed(1)+'ms';
     details.textContent='십자선으로 가격 확인 · 노란 표시: 미확정/참고 봉';
   }catch(e){if(ticket!==epoch||!d.open)return;dispose();status.dataset.state='error';status.textContent='비교 차트 사용 불가 · 기존 NOVA 차트를 이용하세요. ('+String(e.message||'오류').slice(0,120)+')';}
 }
 window.NOVAChartPreview={open,close};
 function init(){get('tvCompareClose')?.addEventListener('click',close);get('tvCompareDialog')?.addEventListener('close',()=>{if(!get('tvCompareDialog')?.open){epoch++;dispose();}});}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();
