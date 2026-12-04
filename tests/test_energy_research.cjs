const assert=require('node:assert/strict');
const {validateReport,validatePro,matches}=require('../static/energy_research.js');
const rows=Array.from({length:178},(_,i)=>({day:'20261007',symbol:String(999999-i).padStart(6,'0')+'.KS'}));
const data={status:'READY',cutoff:'20261127',rule:'ATR_FIRST_TOP2_THEN_ATR5_LT_ATR20_AND_RET5_GT_ZERO',research_only:true,historical_only:true,price_verified:false,orders_enabled:false,rows};
assert.equal(validateReport(data).length,178);
const pro={...data,pro_status:'READY',pro_rule:'ENERGY_FIXED_MEDIAN_TWO_OF_THREE',pro_rows:rows.slice(0,90)};
assert.equal(validatePro(pro,rows).length,90);
for(const bad of [{...pro,pro_rows:rows.slice(0,89)},{...pro,pro_rows:[rows[0],...rows.slice(0,89)]},{...pro,pro_rows:[{day:'20261007',symbol:'111111.KQ'},...rows.slice(1,90)]}])assert.throws(()=>validatePro(bad,rows));
for(const bad of [{...data,orders_enabled:true},{...data,price_verified:true},{...data,rows:rows.slice(1)},{...data,rows:[rows[0],...rows.slice(0,177)]},{...data,rows:[{...rows[0],day:'20261130'},...rows.slice(1)]}])assert.throws(()=>validateReport(bad));
assert.ok(matches(rows,rows[0].symbol,'2026-10-07T00:00:00',false,false));
assert.ok(!matches(rows,rows[0].symbol,'2026-10-07',true,false));
assert.ok(!matches(rows,rows[0].symbol,'2026-10-07',false,true));
assert.ok(!matches(rows,'999999.KQ','2026-10-07',false,false));
const fs=require('node:fs'),vm=require('node:vm');const orig=fs.readFileSync('static/candles.js','utf8'),window={NOVAEnergyHistory:{match:(...args)=>matches(rows,...args),matchPro:(...args)=>matches(pro.pro_rows,...args)}};
let enabled=true;vm.runInNewContext(orig.replace('window.NOVACandles={draw,render,valid,selectPeriod};','window.NOVACandles={energyAt,chartProExplanation,dateWindow,validateArchive,validateWindowSignals,validateReplay,validateAtrDates,matchedResearch,atrResearchAt,history:(v)=>historical=v,fixture:(b,c,t,r)=>{base=b;current=c;timeframe=t;researchLookup=new Map(r.map(x=>[x.date,x]));}};'),{window,document:{getElementById:()=>({checked:enabled})},localStorage:{getItem:()=>null,setItem(){}}});
const chart={dates:['2026-10-07'],open:[100],high:[110],low:[95],close:[105],volume:[1000]},r={date:'2026-10-07',completed:true,price_close:105,energy_setup:{qualified:true}},b={symbol:rows[0].symbol,mode:'스윙',is_demo:false,chart,candle_research:{status:'READY',observations:[r]}};
const api=window.NOVACandles;
api.fixture(b,{chart},'1d',[r]);assert.equal(api.energyAt(chart,0).setup,true);assert.equal(api.energyAt(chart,0).selected,true);assert.equal(api.energyAt(chart,0).pro,true);
api.fixture(b,{chart:{...chart,volume:[999]}},'1d',[r]);assert.equal(api.energyAt({...chart,volume:[999]},0).setup,false);assert.equal(api.energyAt({...chart,volume:[999]},0).selected,true);
for(const tf of ['1w','1mo','1y']){api.fixture(b,{chart},tf,[r]);assert.equal(api.energyAt(chart,0).selected,false);}
api.fixture(b,{chart},'1d',[r]);enabled=false;assert.equal(api.energyAt(chart,0).selected,false);enabled=true;
assert.equal(api.energyAt({...chart,partial:[true]},0).selected,false);
assert.equal(api.energyAt({...chart,display_only:[true]},0).setup,false);
console.log('Energy research guards passed');

const dates=['2026-11-23','2026-11-24','2026-11-25','2026-11-26','2026-11-27','2026-11-30'];
const dchart={dates,open:[100,100,100,100,100,100],high:[110,110,110,110,110,110],low:[90,90,90,90,90,90],close:[105,105,105,105,105,105],volume:[1000,1000,1000,1000,1000,1000],partial:[false,false,false,false,false,true]};
const daily={symbol:'005930.KS',chart:dchart};
let w=api.dateWindow(daily,'2026-11-28',30,true,daily.symbol);
assert.equal(w.selected_day,'2026-11-27');assert.equal(w.after,0);assert.equal(w.chart.dates.at(-1),'2026-11-27');
w=api.dateWindow(daily,'2026-11-24',30,false,daily.symbol);assert.equal(w.before,1);assert.equal(w.after,3);
assert.throws(()=>api.dateWindow(daily,'2026-11-24',30,false,'000660.KS'));
assert.throws(()=>api.dateWindow(daily,'2024-01-01',30,false,daily.symbol));
const a={...w,source:'KRX_ARCHIVE'};
assert.equal(api.validateArchive(a,daily.symbol,'2026-11-24',30,false).selected_day,'2026-11-24');
assert.throws(()=>api.validateArchive({...a,asof:true},daily.symbol,'2026-11-24',30,true));
assert.throws(()=>api.validateArchive({...a,symbol:'000660.KS'},daily.symbol,'2026-11-24',30,false));
console.log('Date window and archive response guards passed');

const verified={status:'READY',pro_status:'READY',energy:['20261007'],pro:['20261007'],research_only:true,price_verified:false};
assert.equal(api.validateWindowSignals(verified,['2026-10-07']).energy.length,1);
assert.equal(api.validateWindowSignals({...verified,pro:['20261008']},['2026-10-07']),null);
assert.equal(api.validateWindowSignals({...verified,energy:['20261008']},['2026-10-07']),null);
api.fixture(b,{chart},'1d',[r]);
api.history({symbol:b.symbol,asof:false,day:'2026-10-07',signals:verified});
window.NOVAEnergyHistory=undefined;
assert.equal(api.energyAt(chart,0).selected,true);
assert.equal(api.energyAt(chart,0).pro,true);
api.history({symbol:b.symbol,asof:true,day:'2026-10-07',signals:verified});
assert.equal(api.energyAt(chart,0).pro,true);
api.history(null);
assert.match(orig,/jumpDate\(day,symbol=null,asof=false,signal=null\)/);
assert.match(orig,/candleDateGo[^\n]*jumpDate[^\n]*null,false/);
assert.match(orig,/candleDateAsOf[^\n]*jumpDate[^\n]*null,true/);
console.log('Independent modes and inline marker fallback passed');

const obs={date:'2026-10-07',price_close:105,completed:true,baseline:'BUY',five_core:'BUY',five_core_status:'READY',outcome_status:'NOT_COMPUTED'};
const replay={status:'READY',research_only:true,method:'KRX_CONTIGUOUS_FIXED_RULES_V1',observation_count:1,observations:[obs]};
assert.ok(api.validateReplay(replay,chart));
assert.equal(api.validateReplay({...replay,observations:[{...obs,price_close:999}]},chart),null);
assert.equal(api.validateReplay({...replay,observations:[{...obs,outcome_status:'EVALUATED'}]},chart),null);
assert.equal(api.validateAtrDates({atr_status:'READY',atr_dates:['20261007']},chart.dates).length,1);
assert.equal(api.validateAtrDates({atr_status:'READY',atr_dates:['20261008']},chart.dates),null);
api.fixture(null,{chart},'1d',[obs]);
api.history({symbol:b.symbol,day:'2026-10-07',asof:true,replay,atrDates:['20261007'],signals:verified});
assert.equal(api.matchedResearch(chart,0).baseline,'BUY');
assert.equal(api.atrResearchAt(chart,0,true).dateOnly,true);
assert.equal(api.atrResearchAt(chart,0),null);
assert.equal(api.energyAt(chart,0).pro,true);
api.history(null);
console.log('Archive replay, auto ATR and fixed date markers passed');

;
// Final decision and asynchronous identity regression (actual app.js functions in a mocked DOM).
(async()=>{
  const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
  const src=fs.readFileSync('static/app.js','utf8');
  new vm.Script(src); // whole app syntax, without executing browser startup
  const take=(start,end)=>{const a=src.indexOf(start),b=src.indexOf(end,a);assert.ok(a>=0&&b>a);return src.slice(a,b);};
  const input={value:'005930.KS'},button={disabled:false},results={hidden:false},fusion={};
  const els={symbolInput:input,results,fusionPanel:fusion,riskEntryInput:{value:''}};
  let messages=[],renders=[],chosen=[],lookups=[],fetches=[],hiddenFusion=0;
  const ctx={AbortController,URLSearchParams,setTimeout,clearTimeout,PREVIEW:false,
    config:{source:'kis',mode:'스윙',cost:15},latest:{symbol:'005930.KS'},pending:null,view:'analyze',analysisGeneration:0,window:{},getStockName:()=>'',
    $:id=>els[id],document:{querySelector:()=>button,body:{classList:{toggle(){}}}},
    showMessage:(...args)=>messages.push(args),setConnection(){},render:d=>renders.push(d),
    renderFusion:()=>hiddenFusion++,safeSession:{get:()=>''},isTicker:s=>/^\d{6}\.(KS|KQ)$/i.test(s),
    lookupNames:(q,signal)=>new Promise(resolve=>lookups.push({q,signal,resolve})),
    chooseStock:x=>{chosen.push(x.symbol);input.value=x.symbol;},searchUI(){},
    fetch:(url,opts)=>new Promise(resolve=>fetches.push({url,opts,resolve}))};
  vm.createContext(ctx);
  vm.runInContext(take('function hasCurrentDecision(d){','function maybeNotify(d){')+
    take('async function resolveInput(raw,signal){','async function copySiteLink(){')+
    take('async function analyze({jumpToChart=false}={}){','// Official OpenDART statements.'),ctx);
  const d={is_demo:false,is_stale:false,signal_is_current:true,signal:'BUY',final_actionable_signal:'BUY',signal_label:'매수 후보',final_reason:'기술 조건 통과'};
  assert.equal(ctx.hasCurrentDecision(d),true);
  for(const bad of [{is_stale:true},{is_demo:true},{signal_is_current:false},{signal_is_current:undefined},{final_actionable_signal:null},{final_actionable_signal:'SELL'},{is_stale:undefined}]){
    const v={...d,...bad};assert.equal(ctx.hasCurrentDecision(v),false);
    if(!v.is_demo)assert.equal(ctx.decisionDisplayLabel(v),'신호 보류');
  }
  assert.match(ctx.decisionDisplayLabel({...d,is_demo:true}),/가상/);
  assert.match(ctx.decisionDisplayReason({...d,final_actionable_signal:null}),/보류/);
  const evidence={...d,symbol:'005930.KS',mode:'스윙',financial_gate:'PASS',risk_veto:false,reference:100,long_stop_reference:95,long_target_reference:110,quality_gate:{checks:[true,true,false,true,false].map(passed=>({passed}))}};
  const summary=ctx.decisionEvidenceSummary(evidence);
  assert.equal(summary.checks,'3/5 충족');
  assert.equal(summary.stop,'-5.00%');
  assert.equal(summary.target,'+10.00%');
  assert.equal(summary.finance,'위험 필터 통과');
  assert.equal(summary.veto,'위험 거부 없음');
  for(const v of [{is_stale:true},{is_demo:true},{signal_is_current:false},{reference:0},{long_stop_reference:null},{long_target_reference:90}]){
    const result=ctx.decisionEvidenceSummary({...evidence,...v});
    assert.equal(result.stop,'미확인');assert.equal(result.target,'미확인');
  }
  assert.equal(ctx.decisionEvidenceSummary({...evidence,quality_gate:{checks:[{passed:true}]}}).checks,'미확인');
  assert.equal(ctx.decisionEvidenceSummary({...evidence,mode:'5분'}).finance,'스윙 국내 종목 전용');
  assert.equal(ctx.decisionEvidenceSummary({...evidence,risk_veto:undefined}).veto,'미확인');
  assert.equal(ctx.decisionEvidenceSummary({...evidence,financial_gate:'UNKNOWN'}).finance,'자료 미확인');

  const tick=()=>new Promise(resolve=>setImmediate(resolve));
  const response=(symbol,mode='스윙')=>({ok:true,json:async()=>({...d,symbol,mode,source:'kis',requested_source:'kis'})});
  // Wrong symbol returned: no render, invalidate previous stock, do not leave disabled.
  let job=ctx.analyze();await tick();fetches.shift().resolve(response('000660.KS'));await job;
  assert.equal(renders.length,0);assert.equal(ctx.latest,null);assert.equal(results.hidden,false);assert.equal(button.disabled,false);assert.ok(hiddenFusion>0);
  // Old lookup is aborted and cannot choose a stock or release the current request's button.
  input.value='삼성전자';let old=ctx.analyze();await tick();const lookup=lookups.shift();
  input.value='000660.KS';let current=ctx.analyze();await tick();const next=fetches.shift();
  assert.equal(lookup.signal.aborted,true);lookup.resolve({results:[{name:'삼성전자',symbol:'005930.KS'}]});await old;
  assert.deepEqual(chosen,[]);assert.equal(input.value,'000660.KS');assert.equal(button.disabled,true);
  next.resolve(response('000660.KS'));await current;assert.equal(renders.length,1);assert.equal(button.disabled,false);
  // Editing the input while an otherwise valid response is in flight must not render it.
  input.value='000660.KS';job=ctx.analyze();await tick();const edited=fetches.shift();
  input.value='005930.KS';edited.resolve(response('000660.KS'));await job;
  assert.equal(renders.length,1);assert.equal(ctx.latest,null);
})().catch(e=>{console.error(e);process.exitCode=1;});

;
// Release shell contract: prevent dead navigation and duplicated DOM identifiers.
{
  const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
  const html=fs.readFileSync('static/index.html','utf8');
  const app=fs.readFileSync('static/app.js','utf8');
  const sw=fs.readFileSync('static/sw.js','utf8');
  const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
  const known=new Set(ids);
  assert.equal(known.size,ids.length,'Duplicate HTML IDs');
  const targetAttrs=[...html.matchAll(/data-(?:research-target|scroll-target|v6-recommend-target)="([^"]+)"/g)];
  for(const [,id] of targetAttrs)assert.ok(known.has(id),'Missing navigation target '+id);
  const views=[...html.matchAll(/data-view="([^"]+)"/g)].map(m=>m[1]);
  for(const view of ['home','analyze','recommendations','research','backtest','finance','watchlist','news','guide']){
    assert.ok(views.includes(view),'Missing view trigger '+view);
    assert.ok(known.has('view-'+view),'Missing view panel '+view);
  }
  for(const [,id] of app.matchAll(/(?:\$\(|setText\(|getElementById\()\s*['"]([^'"]+)['"]\s*[,)]/g)){
    assert.ok(known.has(id),'Missing literal app DOM reference '+id);
  }
  for(const name of ['Panel','Title','Context','State','Validity','Checks','Finance','Veto','Stop','Target','Note']){
    assert.ok(known.has('decisionEvidence'+name),'Missing decision evidence field '+name);
  }
  for(const [,src] of html.matchAll(/<script[^>]+src="([^"]+)"/g)){
    const path=src.split('?')[0];
    if(!path.startsWith('/static/'))continue;
    assert.ok(fs.existsSync('.'+path),'Missing script '+path);
    assert.ok(sw.includes("'"+path+"'"),'Missing offline shell script '+path);
    new vm.Script(fs.readFileSync('.'+path,'utf8'),{filename:path});
  }
  const guard="if(url.pathname.startsWith('/api/')||url.pathname==='/healthz')return;";
  assert.ok(sw.includes(guard),'Preserve network-only API guard');
  assert.ok(sw.indexOf(guard)<sw.indexOf("if(e.request.mode==='navigate')"),'API guard must precede shell caching');
}

// AI PRO is a strict PRO subset, and fallback is not an ML approval.
{
 const {validateAI,aiMode}=require('../static/energy_research.js');
 const base=Array.from({length:48},(_,i)=>({day:new Date(Date.UTC(2025,3,1+i)).toISOString().slice(0,10).replace(/-/g,''),symbol:'005930.KS'}));
 const v={ai_v3_status:'READY',ai_v3_version:'V3-20261202',ai_v3_rows:base.map((x,i)=>({...x,mode:i===0?'BASELINE_FALLBACK':'LEARNED_FILTER'}))};
 assert.equal(validateAI(v,base).length,48);
 assert.equal(aiMode(v.ai_v3_rows,'005930.KS','2025-04-01',false,false),'BASELINE_FALLBACK');
 assert.equal(aiMode(v.ai_v3_rows,'005930.KS','2025-04-01',true,false),null);
 assert.throws(()=>validateAI({...v,ai_v3_rows:[...v.ai_v3_rows.slice(0,47),{...v.ai_v3_rows[0]}]},base));
 const s=api.validateWindowSignals({...verified,ai_v3_status:'READY',ai_v3:[{day:'20261007',mode:'LEARNED_FILTER'}]},['2026-10-07']);
 assert.equal(s.ai_v3_status,'READY');
 const bad=api.validateWindowSignals({...verified,ai_v3_status:'READY',ai_v3:[{day:'20261008',mode:'LEARNED_FILTER'}]},['2026-10-07']);
 assert.equal(bad.ai_v3_status,'UNAVAILABLE');assert.equal(bad.pro.length,1);
}

{
 const {symbolRecords,signalTarget}=require('../static/energy_research.js');
 const sample=[{day:'20250529',symbol:'000660.KS',mode:'BASELINE_FALLBACK'},{day:'20250526',symbol:'000660.KS',mode:'BASELINE_FALLBACK'},{day:'20250602',symbol:'005930.KS',mode:'LEARNED_FILTER'}];
 const r=symbolRecords(sample,'000660.KS');assert.equal(r.length,2);assert.equal(signalTarget(r,'20261202','previous'),'20250529');assert.equal(signalTarget(r,'20250526','next'),'20250529');assert.equal(signalTarget(r,'20250526','previous'),null);assert.equal(signalTarget(r,'20250529','latest'),'20250529');assert.equal(symbolRecords(null,'000660.KS'),null);assert.deepEqual(symbolRecords(sample,'000001.KS'),[]);assert.equal(signalTarget([], '20261202','latest'),null);
}

// The calendar action opens the date controls directly below the plot.
{
 const html=require('node:fs').readFileSync('static/index.html','utf8');
 const section=html.match(/<section id="terminalDate" class="chart-date-fold"[^>]*>([\s\S]*?)<\/section>/);
 assert.ok(section,'Date section missing');
 assert.ok(html.includes('aria-controls="terminalDate"'));
 for(const id of ['candleDateJump','candleDateSpan','candleDateGo','candleDateAsOf','candleDateLatest'])assert.ok(section[1].includes('id="'+id+'"'),id);
 assert.ok(!section[1].includes('<details'));
 assert.ok(html.includes('id="signalExploreKind"'));
}

{
 const {validateExplanations,explanationFor}=require('../static/energy_research.js');
 const keys=pro.pro_rows;
 const evidence={signals:4,signal_days:3,unknown:0,status:'INSUFFICIENT',clean_rate_pct:null,adverse_rate_pct:null,clean_lower_wilson_pct:null,mean_known_net_pct:null};
 const make=x=>({...x,decision_changed:false,stock_probability:null,pattern:'range+cmf',vote_count:2,votes:{range:true,cmf:true,momentum20:false},
  measurements:{range:{value:.5,threshold:.7,operator:'<'},cmf:{value:.2,threshold:.08,operator:'>'},momentum20:{value:.05,threshold:.10,operator:'>'}},pattern_evidence:{...evidence}});
 const report={pro_explanation_status:'READY',pro_explanations:keys.map(make)};
 const result=validateExplanations(report,keys);
 assert.equal(result.length,90);
 assert.equal(explanationFor(result,keys[0].symbol,keys[0].day),result[0]);
 assert.equal(explanationFor(result,keys[0].symbol,'20261008'),null);
 assert.equal(explanationFor(result,keys[0].symbol.replace('.KS','.KQ'),keys[0].day),null);
 assert.equal(explanationFor(result,keys[0].symbol,'2026-10-07'),null);
 for(const bad of [{stock_probability:.9},{symbol:'111111.KQ'},{day:'20261008'},{vote_count:3},{votes:{...result[0].votes,range:false}},
  {pattern_evidence:{...evidence,clean_rate_pct:100}},{pattern_evidence:{...evidence,status:'DESCRIPTIVE_HISTORY'}}]){
  const modified=[{...result[0],...bad},...result.slice(1)];
  assert.throws(()=>validateExplanations({...report,pro_explanations:modified},keys));
 }
 assert.throws(()=>validateExplanations({...report,pro_explanations:[result[1],...result.slice(1)]},keys));
 const supported={signals:30,signal_days:20,unknown:1,status:'DESCRIPTIVE_HISTORY',clean_rate_pct:40,adverse_rate_pct:30,clean_lower_wilson_pct:24,mean_known_net_pct:2};
 assert.equal(validateExplanations({...report,pro_explanations:[{...result[0],pattern_evidence:supported},...result.slice(1)]},keys).length,90);
 console.log('Private PRO exact identity, votes and evidence support guards passed');
}

{
 const {explanationSummary}=require('../static/energy_research.js');
 const e={vote_count:2,votes:{range:true,cmf:true,momentum20:false},measurements:{range:{value:.5,threshold:.7,operator:'<'},cmf:{value:.2,threshold:.08,operator:'>'},momentum20:{value:.05,threshold:.1,operator:'>'}},pattern_evidence:{signals:4,signal_days:3,status:'INSUFFICIENT'}};
 assert.match(explanationSummary(e),/표본 부족/);
 assert.doesNotMatch(explanationSummary(e),/과거 성공률/);
 assert.match(explanationSummary(null),/미조회/);
 const saved=window.NOVAEnergyHistory;
 window.NOVAEnergyHistory={match:(...args)=>matches(rows,...args),matchPro:(...args)=>matches(pro.pro_rows,...args),explanationText:(symbol,day)=>{assert.equal(symbol,b.symbol);assert.equal(day,'20261007');return explanationSummary(e);}};
 api.history(null);api.fixture(b,{chart},'1d',[r]);
 assert.match(api.chartProExplanation(chart,0,0,1),/2026-10-07/);
 assert.match(api.chartProExplanation(chart,0,0,1),/표본 부족/);
 assert.equal(api.chartProExplanation({...chart,partial:[true]},0,0,1),'');
 assert.equal(api.chartProExplanation({...chart,display_only:[true]},0,0,1),'');
 assert.equal(api.chartProExplanation(chart,0,1,2),'');
 api.fixture(b,{chart},'1w',[r]);assert.equal(api.chartProExplanation(chart,0,0,1),'');
 api.fixture({...b,publicExample:true},{chart},'1d',[r]);assert.equal(api.chartProExplanation(chart,0,0,1),'');
 api.fixture({...b,symbol:'111111.KQ'},{chart},'1d',[r]);assert.equal(api.chartProExplanation(chart,0,0,1),'');
 api.fixture(b,{chart},'1d',[r]);enabled=false;assert.equal(api.chartProExplanation(chart,0,0,1),'');enabled=true;
 window.NOVAEnergyHistory=saved;
 console.log('Chart PRO explanation exact daily identity and suppression guards passed');
}
