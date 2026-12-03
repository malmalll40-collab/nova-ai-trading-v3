/* Standalone synthetic comparison. No NOVA token, API or production state. */
'use strict';
(async()=>{
 const el=document.getElementById('chart'),status=document.getElementById('status'),hover=document.getElementById('hover');
 try{
 const L=window.LightweightCharts;
 if(!L?.createChart)throw Error('차트 라이브러리 미설치');
 const data=await fetch('chart-example.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('예시 데이터 없음');return r.json()});
 const chart=L.createChart(el,{autoSize:true,layout:{background:{type:'solid',color:'#151b26'},textColor:'#bac5d5',attributionLogo:true},grid:{vertLines:{color:'#242d3a'},horzLines:{color:'#242d3a'}},timeScale:{timeVisible:true},rightPriceScale:{borderColor:'#435066'}});
 const candles=chart.addSeries(L.CandlestickSeries,{upColor:'#f26369',downColor:'#5d9eec',wickUpColor:'#f26369',wickDownColor:'#5d9eec',borderVisible:false});
 const volume=chart.addSeries(L.HistogramSeries,{priceScaleId:'volume',priceFormat:{type:'volume'},lastValueVisible:false,priceLineVisible:false});
 chart.priceScale('volume').applyOptions({scaleMargins:{top:.8,bottom:0}});
 candles.priceScale().applyOptions({scaleMargins:{top:.08,bottom:.23}});
 const ma=chart.addSeries(L.LineSeries,{color:'#e8bc71',lineWidth:1,priceLineVisible:false,lastValueVisible:false});
 const markers=L.createSeriesMarkers(candles,[]);
 let active='1d';
 function show(period){
 const rows=data[period];if(!Array.isArray(rows)||rows.length<2)throw Error('예시 주기 없음');
 const start=performance.now();
 const x={dates:rows.map(r=>r[0]),partial:rows.map(r=>r[6]===1),display_only:rows.map(()=>false)};
 ['open','high','low','close','volume'].forEach((k,i)=>x[k]=rows.map(r=>r[i+1]));
 // Fixture EMA only. Real integration uses existing NOVA EMA arrays unchanged.
 let value=null;x.ema20=x.close.map((v,i)=>{value=value===null?v:2/21*v+19/21*value;return i<19?null:value;});
 const points=window.NOVAChartAdapter.project(x,period);
 chart.applyOptions({timeScale:{timeVisible:period.endsWith('분'),tickMarkFormatter:t=>typeof t==='number'?new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(t*1000)):null},
 localization:{timeFormatter:t=>typeof t==='number'?new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(t*1000)):typeof t==='string'?t:[t.year,t.month,t.day].map((n,i)=>i?String(n).padStart(2,'0'):n).join('-')}});
 candles.setData(points.candles);volume.setData(points.volume);ma.setData(points.ema20);
 markers.setMarkers(points.markers);
 status.dataset.pending=String(points.markers.length);
 chart.timeScale().fitContent();active=period;
 status.textContent=period+' · '+points.candles.length+'봉 · 가상 데이터 · 데이터 전달 '+(performance.now()-start).toFixed(1)+'ms (화면 전체 로딩시간 아님)';
 status.dataset.state='ready';status.dataset.period=period;
 }
 chart.subscribeCrosshairMove(p=>{const bar=p.seriesData.get(candles);hover.textContent=bar?'시가 '+bar.open+' · 고가 '+bar.high+' · 저가 '+bar.low+' · 종가 '+bar.close:'십자선으로 가격 확인';});
 document.querySelectorAll('[data-period]').forEach(b=>b.addEventListener('click',()=>{try{show(b.dataset.period)}catch(e){status.textContent=e.message;status.dataset.state='error'}}));
 document.getElementById('fit').addEventListener('click',()=>chart.timeScale().fitContent());
 show(active);
 }catch(e){status.textContent='실험 차트 실행 불가 · '+e.message;status.dataset.state='error';}
})();
