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
