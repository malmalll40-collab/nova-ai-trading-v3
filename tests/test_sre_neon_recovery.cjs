const {test,before}=require("node:test");
const assert=require("node:assert/strict");
let recover,handleRecovery,claim,verifyReceiver;
before(async()=>{({recover,handleRecovery,claim,verifyReceiver}=await import("../neon_functions/sre_night/recovery.mjs"));});
const NOW=new Date("2026-12-14T13:45:00Z"),SCHEDULED=new Date("2026-12-14T13:40:00Z");
const DSN="postgresql://nova_sre_night_claim_writer:fixture@ep-fixture.ap-southeast-1.aws.neon.tech/nova_research?sslmode=verify-full";
const ENV={NOVA_SRE_NIGHT_DISPATCH_ENABLED:"1",NOVA_SRE_NIGHT_ACTIONS_TOKEN:"fixture",NOVA_SRE_NIGHT_CLAIM_DSN:DSN,NOVA_SRE_RECOVERY_TRIGGER_ID:"trigger-fixture"};
const MISSING="DRY_RUN_AUDIT_MISSING";
const fail=()=>{throw Error("unexpected IO");};
const defaults={env:ENV,clock:()=>NOW,observer:async()=>MISSING,receiver:async()=>true,claimant:fail,sender:fail};
test("default off, missing credentials and outside occurrence never claim",async()=>{
 assert.equal((await recover("atr",SCHEDULED,{...defaults,env:{}})).state,"RECOVERY_DISABLED");
 assert.equal((await recover("atr",SCHEDULED,{...defaults,env:{NOVA_SRE_NIGHT_DISPATCH_ENABLED:"1"}})).state,"CREDENTIALS_NOT_READY");
 assert.equal((await recover("atr",SCHEDULED,{...defaults,clock:()=>new Date("2026-12-14T14:20:00Z")})).state,"OUTSIDE_REVIEWED_OCCURRENCE");
});
test("receiver change, existing audit and active run hold",async()=>{
 assert.equal((await recover("atr",SCHEDULED,{...defaults,receiver:async()=>false})).state,"RECEIVER_NOT_REVIEWED");
 for(const state of ["ACTIVE_RUN_HOLD","AUDIT_RECEIPT_METADATA_EXISTS","WORKFLOW_UNAVAILABLE"])assert.equal((await recover("atr",SCHEDULED,{...defaults,observer:async()=>state})).state,state);
 assert.equal(await verifyReceiver(async()=>({type:"file",path:"x",sha:"wrong"})),false);
});
test("durable claim once per lane, dispatch only exact day",async()=>{
 const held=new Set(),calls=[];
 const opts={...defaults,claimant:async(dsn,lane,now)=>{const k=lane+now.toISOString().slice(0,10);if(held.has(k))return false;held.add(k);return true;},sender:async(...a)=>{calls.push(a);return true;}};
 assert.equal((await recover("atr",SCHEDULED,opts)).state,"DISPATCH_ACCEPTED_NOT_AUDIT");
 assert.equal((await recover("atr",SCHEDULED,opts)).state,"DURABLE_CLAIM_EXISTS");
 assert.equal((await recover("evolution",SCHEDULED,opts)).state,"DISPATCH_ACCEPTED_NOT_AUDIT");
 assert.deepEqual(calls,[["atr","2026-12-14"],["evolution","2026-12-14"]]);
});
test("fresh post-claim scan and receiver mismatch hold; no retry after timeout",async()=>{
 let states=[MISSING,"ACTIVE_RUN_HOLD"];
 let q=await recover("atr",SCHEDULED,{...defaults,observer:async()=>states.shift(),claimant:async()=>true});
 assert.equal(q.state,"CLAIMED_ACTIVE_RUN_HOLD");assert.equal(q.claim_written,true);
 let verified=[true,false];
 q=await recover("atr",SCHEDULED,{...defaults,receiver:async()=>verified.shift(),claimant:async()=>true});
 assert.equal(q.state,"CLAIMED_RECEIVER_CHANGED");
 q=await recover("atr",SCHEDULED,{...defaults,claimant:async()=>true,sender:async()=>{throw Error("timeout");}});
 assert.equal(q.state,"CLAIMED_RESULT_UNCONFIRMED");assert.equal(q.automatic_retry,false);assert.equal(q.claim_release,false);
});
test("trigger provenance and exact trigger identity",async()=>{
 const req=(id="trigger-fixture",inv="invoke",header="invoke")=>new Request("https://fixture.invalid/",{method:"POST",headers:{"content-type":"application/json",...(header?{"x-neon-trigger-invocation-id":header}:{})},body:JSON.stringify({version:1,invocation_id:inv,trigger:{id,type:"schedule"},data:{scheduled_at:SCHEDULED.toISOString()}})});
 assert.equal((await handleRecovery(req("trigger-fixture","invoke",""),defaults)).status,401);
 assert.equal((await (await handleRecovery(req("wrong"),defaults)).json()).state,"TRIGGER_IDENTITY_HOLD");
 assert.equal((await (await handleRecovery(req("trigger-fixture","wrong"),defaults)).json()).state,"TRIGGER_IDENTITY_HOLD");
 const q=await (await handleRecovery(req(),{...defaults,env:{NOVA_SRE_RECOVERY_TRIGGER_ID:"trigger-fixture"}})).json();
 assert.equal(q.reports.atr.state,"RECOVERY_DISABLED");assert.equal(q.reports.evolution.state,"RECOVERY_DISABLED");
});
function clientFixture({permissions=true,commitError=false,insert=true,clock=NOW}={}){
 const statements=[];
 const makeClient=cfg=>{assert.equal(cfg.ssl.rejectUnauthorized,true);assert.equal(cfg.user,"nova_sre_night_claim_writer");return {
 connect:async()=>{},end:async()=>{},
 query:async(sql,args)=>{
 statements.push(sql);
 if(sql.includes("current_database() AS db"))return {rows:[{db:"nova_research",role:"nova_sre_night_claim_writer"}]};
 if(sql.endsWith("AS allowed"))return {rows:[{allowed:permissions}]};
 if(sql.includes("clock_timestamp() AS actual"))return {rows:[{actual:clock}]};
 if(sql.startsWith("INSERT INTO")){assert.deepEqual(args,["2026-12-14","atr"]);return {rows:insert?[{lane:"atr"}]:[]};}
 if(sql==="COMMIT"&&commitError)throw Error("ambiguous");
 return {rows:[]};
 }};};
 return {makeClient,statements};
}
test("claim enforces restricted TLS role, DB clock, commit and no false success",async()=>{
 let f=clientFixture();
 assert.equal(await claim(DSN,"atr",NOW,f.makeClient),true);
 assert.equal(f.statements.at(-1),"COMMIT");
 f=clientFixture({insert:false});assert.equal(await claim(DSN,"atr",NOW,f.makeClient),false);
 f=clientFixture({permissions:false});await assert.rejects(claim(DSN,"atr",NOW,f.makeClient),/CLAIM_PERMISSIONS/);
 assert.ok(!f.statements.some(s=>s.startsWith("INSERT")));
 f=clientFixture({clock:new Date("2026-12-14T13:44:00Z")});await assert.rejects(claim(DSN,"atr",NOW,f.makeClient),/CLAIM_CLOCK/);
 f=clientFixture({commitError:true});await assert.rejects(claim(DSN,"atr",NOW,f.makeClient),/ambiguous/);
 assert.equal(f.statements.at(-1),"ROLLBACK");
 await assert.rejects(claim(DSN.replace("verify-full","disable"),"atr",NOW,fail),/CLAIM_CONFIG/);
 await assert.rejects(claim(DSN.replace("nova_sre_night_claim_writer","owner"),"atr",NOW,fail),/CLAIM_CONFIG/);
});
