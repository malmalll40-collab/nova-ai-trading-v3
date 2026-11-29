const assert=require('node:assert/strict');const {validate}=require('../static/atr_research.js');const day={day:'20261127',scope_count:300,core_count:2,qualified_count:2,rows:[{code:'000001',market:'KOSPI',atr_pct:4,liquidity_rank:1},{code:'000002',market:'KOSDAQ',atr_pct:3,liquidity_rank:2}]};const report={schema:'nova-atr-first-historical-v1',cutoff:'20261127',research_only:true,orders_enabled:false,calendar_verified:false,inventory_verified:false,days:[day]};assert.equal(validate(report).length,1);for(const bad of [{...report,orders_enabled:true},{...report,days:[{...day,day:'20261130'}]},{...report,days:[{...day,rows:[{...day.rows[0],atr_pct:4.1},day.rows[1]]}]},{...report,days:[{...day,rows:[day.rows[0],day.rows[0]]}]}])assert.throws(()=>validate(bad));assert.equal(validate({...report,days:[{...day,core_count:0,qualified_count:0,rows:[]}]}).length,1);console.log('ATR historical report validation passed');

const {match}=require('../static/atr_research.js');
const bar={open:100,high:110,low:95,close:105,volume:1000};
const enriched={...report,days:[{...day,rows:[{...day.rows[0],ohlcv:bar},day.rows[1]]}]};
const parsed=validate(enriched);const chart=Object.fromEntries(Object.entries(bar).map(([k,v])=>[k,[v]]));
assert.equal(match(parsed,'000001','20261127',chart,0).code,'000001');
assert.equal(match(parsed,'000001.KS','20261127',chart,0).code,'000001');
assert.equal(match(parsed,'000001.KQ','20261127',chart,0),null);
assert.equal(match(parsed,'000002','20261127',chart,0),null);
assert.equal(match(parsed,'000003','20261127',chart,0),null);
assert.equal(match(parsed,'000001','20261126',chart,0),null);
for(const c of [{...chart,close:[106]},{...chart,volume:[999]},{...chart,partial:[true]},{...chart,display_only:[true]}])assert.equal(match(parsed,'000001','20261127',c,0),null);
assert.throws(()=>validate({...enriched,days:[{...day,rows:[{...day.rows[0],ohlcv:{...bar,low:120}},day.rows[1]]}]}));
const fs=require('node:fs'),vm=require('node:vm');
const orig=fs.readFileSync('static/candles.js','utf8');
const window={NOVAATRResearch:{match:(symbol,date,c,i)=>match(parsed,symbol,date,c,i)}};
vm.runInNewContext(orig.replace('window.NOVACandles={draw,render,valid,selectPeriod};','window.NOVACandles={atrResearchAt,fixture:(b,c,t)=>{base=b;current=c;timeframe=t;}};'),{window,document:{getElementById:()=>({checked:true})},localStorage:{getItem:()=>null,setItem(){}}});
const c={...chart,dates:['2026-11-27']};const api=window.NOVACandles;
for(const t of ['1d','analysis']){api.fixture({symbol:'000001',mode:'스윙'},{chart:c},t);assert.ok(api.atrResearchAt(c,0));}
for(const t of ['1w','1mo','1y','analysis']){api.fixture({symbol:'000001',mode:'5분'},{chart:c},t);assert.equal(api.atrResearchAt(c,0),null);}
console.log('ATR chart exact matching and timeframe guards passed');

const {summary,dateMatch}=require('../static/atr_research.js');
assert.deepEqual(summary(parsed,'000001.KS',{dates:['2026-11-27']},0,1),{total:1,inRange:1,withBar:1});
assert.deepEqual(summary(parsed,'000002',{dates:['2026-11-27']},0,1),{total:1,inRange:1,withBar:0});
assert.deepEqual(summary(parsed,'000001',{dates:['2026-11-26']},0,1),{total:1,inRange:0,withBar:0});
assert.equal(dateMatch(parsed,'000001','20261127',{...chart,close:[106]},0).code,'000001');
assert.equal(dateMatch(parsed,'000001','20261127',{...chart,partial:[true]},0),null);
assert.equal(dateMatch(parsed,'000001','20261127',{...chart,display_only:[true]},0),null);
assert.equal(dateMatch(parsed,'000002','20261127',chart,0),null);
const w2={};let enabled=true;
vm.runInNewContext(orig.replace('window.NOVACandles={draw,render,valid,selectPeriod};','window.NOVACandles={signalChartSummary,shouldUseAnalysisSignalChart,fixture:(b,c,t,r)=>{base=b;current=c;timeframe=t;researchLookup=new Map(r.map(x=>[x.date,x]));}};'),{window:w2,document:{getElementById:()=>({checked:enabled})},localStorage:{getItem:()=>null,setItem(){}}});
const a2=w2.NOVACandles, d2=['2026-11-26','2026-11-27'], cb={dates:d2,open:[90,100],high:[99,110],low:[89,95],close:[98,105],volume:[900,1000]}, rr=[{date:d2[0],baseline:'HOLD',completed:true,price_close:98},{date:d2[1],baseline:'BUY',completed:true,price_close:105}];
const bb={mode:'스윙',is_demo:false,chart:cb,candle_research:{status:'READY',observations:rr}};
const different={...cb,volume:[901,1001]};
a2.fixture(bb,{chart:different},'1d',rr);assert.equal(a2.signalChartSummary(different).marks,0);assert.equal(a2.shouldUseAnalysisSignalChart(different),true);
a2.fixture(bb,{chart:cb},'1d',rr);assert.equal(a2.signalChartSummary(cb).marks,1);assert.equal(a2.shouldUseAnalysisSignalChart(cb),false);
a2.fixture(bb,{chart:different},'1d',rr);enabled=false;assert.equal(a2.shouldUseAnalysisSignalChart(different),false);enabled=true;
a2.fixture({...bb,is_demo:true},{chart:different},'1d',rr);assert.equal(a2.shouldUseAnalysisSignalChart(different),false);
a2.fixture(bb,{chart:different},'1w',rr);assert.equal(a2.shouldUseAnalysisSignalChart(different),false);
a2.fixture({...bb,candle_research:{status:'READY',observations:[]}},{chart:different},'1d',[]);assert.equal(a2.shouldUseAnalysisSignalChart(different),false);
console.log('Signal visibility fallback and explicit mismatch date marks passed');
