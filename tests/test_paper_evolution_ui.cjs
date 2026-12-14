const {test}=require('node:test'),assert=require('node:assert/strict');
const {validate}=require('../static/paper_evolution_ui.js');
const ids=['breakout_next_open','breakout_limit_half_atr','side_release_next_open'];
const h='a'.repeat(64);
function scope(){return {virtual_only:true,orders_enabled:false,signal_authorized:false,auto_apply:false,adoption:'HOLD',independent_performance_verified:false,production_mutation:false,provider_calls:0,db_write:false,policy_sha256:h};}
function fb(){return {...scope(),state:'COLLECTING',proposals:[],settled_rounds:0,pending_rounds:0,missing_rounds:0,blocked_rounds:0,diagnostics:Object.fromEntries(ids.map(id=>[id,{fills:0,unfilled:0,mean_round_return_pct:null,win_pct:null,unfilled_pct:null,fee_drag_per_round_pct:null,worst_round_daily_mdd_pct:null,negative_rounds:0,cause_verified:false}]))};}
function rg(){return {...scope(),state:'REGISTRY_REVIEW_ONLY',registered:1,registered_total:1,feedback_state:'DISCOVERY_REVIEW_ONLY',reviews:[{challenger:ids[1],freeze_sha256:h,stored_at:'2026-12-10T09:20:00+09:00',registry_readback_verified:true,shadow_guard:{...scope(),state:'SHADOW_COLLECTING',production_policy_unchanged:true,shadow_execution_authorized:false,fallback_required:false,future_settled_rounds:0}}]};}
test('empty feedback never displays invented zero return',()=>{const q=validate(fb());assert.equal(q.cards.length,3);assert.ok(q.cards[0].lines.includes('회차 평균 수익률 —'));});
test('registry view remains review only',()=>{const q=validate(rg());assert.equal(q.type,'registry');assert.ok(q.cards[0].lines.includes('운영 적용 보류'));});
test('reject unobserved performance and enabled flags',()=>{const x=fb();x.diagnostics[ids[0]].mean_round_return_pct=0;assert.throws(()=>validate(x));for(const k of ['auto_apply','orders_enabled','signal_authorized'])assert.throws(()=>validate({...fb(),[k]:true}));});
test('reject unsafe guard and duplicate challengers',()=>{let x=rg();x.reviews[0].shadow_guard.auto_apply=true;assert.throws(()=>validate(x));x=rg();x.registered_total=2;x.reviews.push(x.reviews[0]);assert.throws(()=>validate(x));});
test('show blocked status without results and reject unknown report',()=>{assert.equal(validate({...scope(),state:'FEEDBACK_BLOCKED',proposals:[]}).cards.length,0);assert.throws(()=>validate({state:'FAKE'}));});

test('server research is owner-only, explicit and invalidated on local selection or lock',()=>{
 const fs=require('node:fs'),path=require('node:path');
 const read=p=>fs.readFileSync(path.join(__dirname,'..',p),'utf8');
 const cloud=read('static/paper_cloud.js'),ui=read('static/paper_evolution_ui.js');
 assert.match(cloud,/request\('evolution\/'\+kind,undefined,credential\)/);
 assert.match(cloud,/if\(!secret\|\|busy\|\|pending/);
 assert.match(cloud,/credential=owner.value;owner.value=''/);
 assert.match(cloud,/evolution\?\.hidden!==false\|\|secret\|\|busy\|\|pending/);
 assert.match(ui,/d\?\.requestId!==pendingRequest/);
 assert.match(ui,/pendingRequest=null;serverSource=false/);
 assert.match(ui,/nova-paper-evolution-lock/);
 assert.doesNotMatch(ui,/localStorage|sessionStorage|setInterval|fetch\(/);
});
