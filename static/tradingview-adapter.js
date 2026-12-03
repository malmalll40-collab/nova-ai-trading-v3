/* NOVA data adapter for Lightweight Charts v5. No requests or signal decisions. */
(function(root){
 'use strict';
 const fields=['open','high','low','close','volume'];
 const periods=new Set(['1d','1w','1mo','1y','5분','15분','1분']);
 const validDay=d=>/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
 function timeFor(date,period){
   if(typeof date!=='string'||!validDay(date.slice(0,10)))throw Error('INVALID_DATE');
   if(!period.endsWith('분'))return date.slice(0,10);
   // Explicit time zone required: never interpret Korean candles as local-device time.
   if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/.test(date))throw Error('MISSING_TIMEZONE');
   const t=Date.parse(date)/1000;
   if(!Number.isInteger(t))throw Error('INVALID_TIME');
   return t;
 }
 function project(x,period){
   if(!periods.has(period)||!Array.isArray(x?.dates)||x.dates.length<2)throw Error('INVALID_PERIOD_OR_BARS');
   const n=x.dates.length;
   if(!fields.every(k=>Array.isArray(x[k])&&x[k].length===n))throw Error('ARRAY_LENGTH');
   for(const k of ['partial','display_only'])if(x[k]!=null&&(!Array.isArray(x[k])||x[k].length!==n||x[k].some(v=>typeof v!=='boolean')))throw Error('INVALID_FLAGS');
   const candles=[],volume=[],ema20=[],ema50=[],markers=[];
   let previous=null;
   for(let i=0;i<n;i++){
     const time=timeFor(x.dates[i],period),[open,high,low,close,v]=fields.map(k=>x[k][i]);
     if(previous!==null&&time<=previous)throw Error('NON_ASCENDING_TIME');
     if(![open,high,low,close,v].every(Number.isFinite)||Math.min(open,high,low,close)<=0||v<0||low>Math.min(open,close)||high<Math.max(open,close))throw Error('INVALID_OHLCV');
     previous=time;
     const pending=x.partial?.[i]===true,display=x.display_only?.[i]===true,up=close>=open;
     const color=up?'#f26369':'#5d9eec';
     const bar={time,open,high,low,close};
     if(pending||display){bar.color=up?'#a05e65':'#527aa0';bar.wickColor='#dcb675';bar.borderColor='#dcb675';
       markers.push({time,position:'aboveBar',color:'#dcb675',shape:'circle',text:display?'참고':'미확정'});}
     candles.push(bar);
     volume.push({time,value:v,color:pending||display?'#706445':up?'#b35157':'#4e80b4'});
     for(const [key,target] of [['ema20',ema20],['ema50',ema50]])if(Number.isFinite(x[key]?.[i])&&x[key][i]>0)target.push({time,value:x[key][i]});
   }
   return {candles,volume,ema20,ema50,markers};
 }
 function signalMarkers(x,period,approved){
   // approved: exact OHLCV-matched observations already authorized for display by NOVA,
   // not the analysis result, not current recommendations. No inference.
   if(!['1d'].includes(period))return [];
   const data=project(x,period),out=[];
   for(const a of approved||[]){
     const i=a?.index;
     if(!Number.isInteger(i)||i<0||i>=x.dates.length||x.partial?.[i]||x.display_only?.[i])continue;
     if(a.completed!==true||a.date!==x.dates[i].slice(0,10)||!fields.every(k=>a[k]===x[k][i]))continue;
     if(!['BUY','SELL'].includes(a.signal))continue;
     out.push({time:data.candles[i].time,position:a.signal==='BUY'?'belowBar':'aboveBar',color:a.signal==='BUY'?'#f26369':'#5d9eec',shape:a.signal==='BUY'?'arrowUp':'arrowDown',text:a.signal==='BUY'?'과거 매수':'과거 매도'});
   }
   return out.sort((a,b)=>a.time.localeCompare(b.time));
 }
 const api={project,signalMarkers};
 if(typeof module==='object'&&module.exports)module.exports=api;
 else root.NOVAChartAdapter=api;
})(typeof window==='object'?window:globalThis);
