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
 let active='1d';
 function show(period){
 const rows=data[period];if(!Array.isArray(rows)||rows.length<2)throw Error('예시 주기 없음');
 const start=performance.now(),points=rows.map(r=>{
 const time=r[0].length===10?r[0]:Math.floor(Date.parse(r[0])/1000);
 if(typeof time==='number'&&!Number.isFinite(time)||!r.slice(1,6).every(Number.isFinite)||r[3]>Math.min(r[1],r[4])||r[2]<Math.max(r[1],r[4]))throw Error('예시 봉 오류');
 return {time,open:r[1],high:r[2],low:r[3],close:r[4],vol:r[5]};
 });
 candles.setData(points.map(({vol,...p})=>p));volume.setData(points.map(p=>({time:p.time,value:p.vol,color:p.close>=p.open?'#b35157':'#4e80b4'})));
 ma.setData(points.flatMap((p,i)=>i<19?[]:[{time:p.time,value:points.slice(i-19,i+1).reduce((a,b)=>a+b.close,0)/20}]));
 chart.timeScale().fitContent();active=period;
 status.textContent=period+' · '+points.length+'봉 · 가상 데이터 · 데이터 전달 '+(performance.now()-start).toFixed(1)+'ms (화면 전체 로딩시간 아님)';
 status.dataset.state='ready';status.dataset.period=period;
 }
 chart.subscribeCrosshairMove(p=>{const bar=p.seriesData.get(candles);hover.textContent=bar?'시가 '+bar.open+' · 고가 '+bar.high+' · 저가 '+bar.low+' · 종가 '+bar.close:'십자선으로 가격 확인';});
 document.querySelectorAll('[data-period]').forEach(b=>b.addEventListener('click',()=>{try{show(b.dataset.period)}catch(e){status.textContent=e.message;status.dataset.state='error'}}));
 document.getElementById('fit').addEventListener('click',()=>chart.timeScale().fitContent());
 show(active);
 }catch(e){status.textContent='실험 차트 실행 불가 · '+e.message;status.dataset.state='error';}
})();
