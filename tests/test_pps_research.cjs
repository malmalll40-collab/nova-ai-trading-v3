const test=require('node:test');
const assert=require('node:assert/strict');
const {createHash,webcrypto}=require('node:crypto');
const {validate,parseReceipt,filterRows,params}=require('../static/pps_research.js');
function sample(){
 const features={p20:.8,p120:.55,peer_rs:.8,atr_pct:.03,vr:1.2,dist_atr:.5};
 return {protocol:'NOVA-PPS-20261205-V1',kind:'PREOPEN_RESEARCH_DRAFT',research_only:true,
 orders_enabled:false,external_timestamp_verified:false,prospective_receipt:false,ai_lane_status:'NOT_AVAILABLE',
 parameters:{...params},source_sha256:'a'.repeat(64),decision_day:'20261207',entry_day:'20261208',
 selection:{day:'20261207',orders_enabled:false,activation_authorized:false,eligible_count:3,atr:['000001'],energy:['000001'],pro:[]},
 records:[{code:'000001',market:'KOSPI',lanes:['atr','energy','core_eligible_scope'],status:'READY',features,score:4,selected_pps:true,core_pps:false},
 {code:'000002',market:'KOSDAQ',lanes:['core_eligible_scope'],status:'READY',features:{...features,p120:.95},score:4,selected_pps:false,core_pps:true},
 {code:'000003',market:null,lanes:['core_eligible_scope'],status:'UNAVAILABLE',features:null,selected_pps:null,core_pps:null,score:null}]};
}
function envelope(p){
 const raw=JSON.stringify(p);
 return '{"payload":'+raw+',"sha256":"'+createHash('sha256').update(raw).digest('hex')+'"}';
}
test('valid receipt and correct lane-specific PPS conditions',async()=>{
 const p=await parseReceipt(envelope(sample()),webcrypto);
 assert.equal(filterRows(p,'','all',true).length,2);
 assert.equal(filterRows(p,'000001.KS','atr',true).length,1);
 assert.equal(filterRows(p,'000001','core_eligible_scope',true).length,0);
 assert.equal(filterRows(p,'000002','core_eligible_scope',true).length,1);
 assert.equal(filterRows(p,'000003','all',false)[0].status,'UNAVAILABLE');
 assert.equal(filterRows(p,'999999','all',false).length,0);
});
test('tampered bytes and rehashed incorrect flags rejected',async()=>{
 await assert.rejects(parseReceipt(envelope(sample()).replace('0.55','0.56'),webcrypto),/digest/);
 const p=sample();p.records[0].selected_pps=false;
 await assert.rejects(parseReceipt(envelope(p),webcrypto),/flags/);
});
test('reject activation, invalid date, duplicate, selection mismatch and missing values',()=>{
 for(const mutate of [p=>p.orders_enabled=true,p=>p.decision_day='20261232',p=>p.records[1].code=p.records[0].code,p=>p.selection.pro=['000002'],p=>p.records[0].features.p120=null,p=>p.records[2].selected_pps=false,p=>p.parameters.position120_lower=0]){
  const p=sample();mutate(p);assert.throws(()=>validate(p));
 }
});
test('zero candidates is a valid research record',()=>{
 const p=sample();p.records=[];p.selection.atr=[];p.selection.energy=[];
 assert.deepEqual(filterRows(validate(p),'','all',false),[]);
});
test('unverified or unsupported input cannot masquerade as a receipt',async()=>{
 await assert.rejects(parseReceipt('{}',webcrypto),/format/);
 await assert.rejects(parseReceipt(envelope(sample()),{}),/file/);
 const p=sample();p.external_timestamp_verified=true;assert.throws(()=>validate(p),/identity/);
});
