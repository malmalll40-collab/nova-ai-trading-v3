const test=require('node:test'),assert=require('node:assert/strict');
const {validate}=require('../static/paper_league_ui.js');
const ids=['breakout_next_open','breakout_limit_half_atr','side_release_next_open'];
function sample(){return {state:'NO_OBSERVATION_BATCHES',observed_batches:0,virtual_only:true,orders_enabled:false,ranking_authorized:false,independent_performance_verified:false,signal_authorized:false,db_write:false,provider_calls:0,initial_capital:10000000,comparison_order:[],arms:Object.fromEntries(ids.map(id=>[id,{cash:10000000,rounds:0,filled:0,wins:0,fees:0,no_fill:0,no_fill_rounded:0,no_budget:0,net_pct:null,win_pct:null,round_end_mdd_pct:null}]))};}
test('empty report preserves null performance',()=>{assert.equal(validate({paper_league:sample()}).arms[ids[0]].net_pct,null);});
test('invented return, unsafe ranking or order permission rejected',()=>{for(const mutate of [r=>r.arms[ids[0]].net_pct=0,r=>r.orders_enabled=true,r=>r.comparison_order=[ids[0]],r=>r.arms[ids[0]].cash=999]){const r=sample();mutate(r);assert.throws(()=>validate(r));}});
test('settled report reconciles cash and return',()=>{const r=sample();r.state='COMPLETE_RESEARCH';r.observed_batches=1;for(const a of Object.values(r.arms))Object.assign(a,{rounds:1,filled:1,wins:1,cash:10100000,net_pct:1,win_pct:100,round_end_mdd_pct:0});assert.equal(validate(r).arms[ids[0]].net_pct,1);r.arms[ids[0]].net_pct=99;assert.throws(()=>validate(r));});

function withRegimes(r){
 r.regime_basis='FROZEN_OBSERVATION_TIME_SELECTED_PNL_NOT_REGIME_RETURN';
 r.regime_attribution=Object.fromEntries(ids.map(id=>[id,Object.fromEntries(['A','D','S','V','U'].map(k=>[k,{selected:0,filled:0,wins:0,no_fill:0,no_fill_rounded:0,no_budget:0,pnl_krw:0,fees_krw:0,win_pct:null}]))]));
 return r;
}
test('regime viewer accepts old artifacts and empty new artifacts',()=>{
 assert.equal(validate(sample()).regime_attribution,null);
 assert.equal(validate(withRegimes(sample())).regime_attribution[ids[0]].D.win_pct,null);
});
test('regime viewer reconciles settled money and counts',()=>{
 const r=withRegimes(sample());r.state='COMPLETE_RESEARCH';r.observed_batches=1;
 for(const id of ids){
 Object.assign(r.arms[id],{rounds:1,filled:1,wins:1,fees:100,cash:10100000,net_pct:1,win_pct:100,round_end_mdd_pct:0});
 Object.assign(r.regime_attribution[id].D,{selected:1,filled:1,wins:1,pnl_krw:100000,fees_krw:100,win_pct:100});
 }
 assert.equal(validate(r).regime_attribution[ids[0]].D.pnl_krw,100000);
 r.regime_attribution[ids[0]].D.pnl_krw+=1;assert.throws(()=>validate(r),/REGIME_RECONCILE/);
});
test('regime viewer blocks invented metrics and scope',()=>{
 for(const mutate of [r=>r.regime_attribution[ids[0]].A.win_pct=0,r=>r.regime_attribution[ids[0]].D.pnl_krw=1,r=>delete r.regime_attribution[ids[0]].S,r=>r.regime_basis='return']){
 const r=withRegimes(sample());mutate(r);assert.throws(()=>validate(r));
 }
});
