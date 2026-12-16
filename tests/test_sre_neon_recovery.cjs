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

test("live preflight only exact scheduled trigger, with recovery disabled",async()=>{
 const {handlePreflight}=await import("../neon_functions/sre_night/recovery.mjs");
 const at="2026-12-13T00:00:00.000Z",clock=()=>new Date("2026-12-13T00:01:00Z");
 const env={...ENV,NOVA_SRE_NIGHT_DISPATCH_ENABLED:"0",NOVA_SRE_PREFLIGHT_TRIGGER_ID:"trigger-preflight",NOVA_SRE_PREFLIGHT_SCHEDULED_AT:at};
 const request=(id="trigger-preflight",scheduled=at,head="fixture")=>new Request("https://fixture.invalid/preflight",{method:"POST",headers:{"content-type":"application/json",...(head?{"x-neon-trigger-invocation-id":head}:{})},body:JSON.stringify({version:1,invocation_id:"fixture",trigger:{type:"schedule",id},data:{scheduled_at:scheduled}})});
 const deps={env,clock,checkReceiver:async()=>true,checkDb:async()=>true};
 assert.equal((await handlePreflight(request("trigger-preflight",at,""),deps)).status,401);
 assert.equal((await (await handlePreflight(request("wrong"),deps)).json()).state,"PREFLIGHT_TRIGGER_HOLD");
 assert.equal((await (await handlePreflight(request("trigger-preflight","2026-12-13T00:02:00Z"),deps)).json()).state,"PREFLIGHT_WINDOW_HOLD");
 assert.equal((await (await handlePreflight(request(),{...deps,env:{...env,NOVA_SRE_NIGHT_DISPATCH_ENABLED:"1"},checkDb:fail})).json()).state,"PREFLIGHT_DISPATCH_NOT_DISABLED");
 assert.equal((await (await handlePreflight(request(),{...deps,checkReceiver:async()=>false,checkDb:fail})).json()).state,"PREFLIGHT_RECEIVER_MISMATCH");
 assert.equal((await (await handlePreflight(request(),{...deps,checkDb:async()=>false})).json()).state,"PREFLIGHT_DB_UNCONFIRMED");
 const ok=await (await handlePreflight(request(),deps)).json();
 assert.equal(ok.state,"PREFLIGHT_OK");assert.equal(ok.db_write,false);assert.equal(ok.dispatch_requested,false);assert.equal(ok.github_write_verified,false);
});
test("cloud database preflight only reads and checks verified TLS",async()=>{
 const {preflightDb}=await import("../neon_functions/sre_night/recovery.mjs");
 const statements=[];
 const client=(tls=true)=>()=>({connection:{stream:{encrypted:true,authorized:tls}},connect:async()=>{},end:async()=>{},query:async(sql)=>{statements.push(sql);if(sql.includes("current_database() AS db"))return {rows:[{db:"nova_research",role:"nova_sre_night_claim_writer",ro:"on"}]};if(sql.endsWith("AS allowed"))return {rows:[{allowed:true}]};if(sql.includes("clock_timestamp() AS actual"))return {rows:[{actual:new Date()}]};return {rows:[]};}});
 await assert.rejects(preflightDb(DSN,client(false)),/TLS_NOT_VERIFIED/);
 assert.equal(statements.length,0);
 assert.equal(await preflightDb(DSN,client()),true);
 assert.equal(statements[0],"BEGIN READ ONLY");
 assert.equal(statements.at(-1),"ROLLBACK");
 assert.ok(!statements.some(s=>/^INSERT|^UPDATE|^DELETE|^COMMIT/.test(s)));
});
test("only fixed database diagnostics leave the function",async()=>{
 const {preflightReason}=await import("../neon_functions/sre_night/recovery.mjs");
 assert.equal(preflightReason({message:DSN,code:DSN}),"UNCLASSIFIED");
 assert.equal(preflightReason({message:DSN,code:"28P01"}),"28P01");
 assert.equal(preflightReason(new Error("TLS_NOT_VERIFIED")),"TLS_NOT_VERIFIED");
});
test("independent dispatch is time, trigger, receiver and inventory bound",async()=>{
 const {backup}=await import("../neon_functions/sre_night/backup.mjs");
 const env={...ENV,NOVA_SRE_BACKUP_ENABLED:"1",NOVA_SRE_ARCHIVE_TRIGGER_ID:"clock"};
 const body={version:1,invocation_id:"i",trigger:{type:"schedule",id:"clock"},data:{scheduled_at:"2026-12-13T23:03:00Z"}};
 const start=Date.parse(body.data.scheduled_at),clock=()=>start+1;
 const path=".github/workflows/daily-krx-archive.yml";
 const file={path,type:"file",sha:"37d41b3701f78250a2eabbc77e4e6e5c87d35712"};
 const rows=[],writes=[];
 const request=async (url,opts)=>{
  if(opts.method==="POST"){writes.push(JSON.parse(opts.body));return {status:204};}
  return Response.json(url.includes("/contents/")?file:url.includes("/runs?")?{total_count:rows.length,workflow_runs:rows}:{path,state:"active"});
 };
 const run=extra=>backup(body,"i",{env,clock,request,...extra});
 assert.equal(await run({env:{}}),"TRIGGER_HOLD");
 assert.equal(await run({env:{...env,NOVA_SRE_BACKUP_ENABLED:"0"}}),"DISABLED");
 assert.equal(await run({clock:()=>start+120000}),"TIME_HOLD");
 assert.equal(await run(),"DISPATCH_ACCEPTED_NOT_RESULT");
 assert.deepEqual(writes,[{ref:"main",inputs:{backup_epoch:String(start/1000)}}]);
 rows.push({created_at:body.data.scheduled_at,event:"schedule",status:"queued",head_branch:"main",head_repository:{full_name:"malmalll40-collab/nova-ai-trading-v3"}});
 assert.equal(await run(),"ACTIVE_HOLD");rows[0].status="completed";
 assert.equal(await run(),"SLOT_ALREADY_DELIVERED");
 file.sha="changed";assert.equal(await run(),"REVIEW_REQUIRED");
 body.data.scheduled_at="2026-12-12T23:03:00Z";
 assert.equal(await run({clock:()=>Date.parse(body.data.scheduled_at)}),"SESSION_HOLD");
 assert.equal(writes.length,1);
});
test("reviewed receiver hashes match the deployed files",async()=>{
 const fs=require("node:fs"),crypto=require("node:crypto");
 const {verifyReceiver}=await import("../neon_functions/sre_night/recovery.mjs");
 function blob(path){
  const bytes=fs.readFileSync(path);
  return crypto.createHash("sha1").update("blob "+bytes.length+"\0").update(bytes).digest("hex");
 }
 assert.equal(await verifyReceiver(async url=>{
  const path=url.slice("/contents/".length);
  return {type:"file",path,sha:blob(path)};
 }),true);
 const src=fs.readFileSync("neon_functions/sre_night/backup.mjs","utf8");
 for(const wf of ["daily-krx-archive","aae-etf-daily","nova-atr-guarded-research","nova-evolution-guarded-research"])
  assert.ok(src.includes(blob(".github/workflows/"+wf+".yml")));
});


test("independent primary audit uses exact slots, opt-in, receipt and pinned receiver guards",async()=>{
 const {backup}=await import("../neon_functions/sre_night/backup.mjs");
 const baseEnv={...ENV,NOVA_SRE_BACKUP_ENABLED:"1",NOVA_SRE_AUDIT_TRIGGER_ID:"audit-clock",NOVA_SRE_PRIMARY_AUDIT_ENABLED:"1"};
 const mk=(at)=>({version:1,invocation_id:"audit-id",trigger:{type:"schedule",id:"audit-clock"},data:{scheduled_at:at}});
 const repo="malmalll40-collab/nova-ai-trading-v3";
 const known={
  "nova-atr-guarded-research.yml":"01adaba1a03d6627e4edf25627d96f8c21fb8691",
  "nova-evolution-guarded-research.yml":"220ab9b803b015bc52afb2100c0cae25cb7597ed"
 };
 let receipt=false,active=false,changed=false,late=false,now=0;
 const writes=[];
 const request=async(url,opts)=>{
  const u=new URL(url),name=u.pathname.split("/").filter(Boolean).at(-1);
  if(opts.method==="POST"){writes.push({path:u.pathname,body:JSON.parse(opts.body)});return {status:204};}
  if(u.pathname.includes("/contents/"))return Response.json({type:"file",path:".github/workflows/"+name,sha:changed?"wrong":known[name]});
  if(u.pathname.endsWith("/artifacts"))return Response.json({total_count:1,artifacts:[{name:receipt?"nova-sre-atr-night-20261216":"other",expired:false}]});
  if(u.pathname.endsWith("/runs")){
   if(u.searchParams.has("status"))return Response.json({total_count:active?1:0,workflow_runs:[]});
   const rows=receipt?[{id:1,event:"schedule",status:"completed",conclusion:"success",created_at:"2026-12-16T05:52:00Z",head_branch:"main",head_repository:{full_name:repo}}]:[];
   return Response.json({total_count:rows.length,workflow_runs:rows});
  }
  return Response.json({state:"active",path:".github/workflows/"+name});
 };
 const invoke=(at,extra={})=>{const b=mk(at);now=Date.parse(at);return backup(b,"audit-id",{env:baseEnv,clock:()=>now+(late?120000:1),request,...extra});};
 const atr="2026-12-16T12:11:00Z",evo="2026-12-16T12:26:00Z";
 assert.equal(await invoke(atr,{env:{...baseEnv,NOVA_SRE_PRIMARY_AUDIT_ENABLED:"0"}}),"AUDIT_DISABLED");
 assert.equal(await invoke(atr,{env:{...baseEnv,NOVA_SRE_AUDIT_TRIGGER_ID:"wrong"}}),"TRIGGER_HOLD");
 assert.equal(await invoke("2026-12-16T12:10:00Z"),"SESSION_HOLD");
 receipt=true;assert.equal(await invoke(atr),"AUDIT_RECEIPT_METADATA_EXISTS");receipt=false;
 active=true;assert.equal(await invoke(atr),"ACTIVE_RUN_HOLD");active=false;
 changed=true;assert.equal(await invoke(atr),"REVIEW_REQUIRED");changed=false;
 late=true;assert.equal(await invoke(atr),"TIME_HOLD");late=false;
 assert.equal(await invoke(atr),"DISPATCH_ACCEPTED_NOT_RESULT");
 assert.equal(await invoke(evo),"DISPATCH_ACCEPTED_NOT_RESULT");
 assert.equal(writes.length,2);
 assert.ok(writes[0].path.endsWith("/nova-atr-guarded-research.yml/dispatches"));
 assert.ok(writes[1].path.endsWith("/nova-evolution-guarded-research.yml/dispatches"));
 for(const x of writes){assert.equal(x.body.inputs.mode,"outcomes");assert.equal(x.body.ref,"main");assert.ok(!x.body.inputs.sre_day);}
});


test("coordinated KST migration accepts exact old and new receiver bytes only",async()=>{
 const fs=require("node:fs"),crypto=require("node:crypto");
 const {verifyReceiver}=await import("../neon_functions/sre_night/recovery.mjs");
 const {backup}=await import("../neon_functions/sre_night/backup.mjs");
 const prior={".github/workflows/nova-atr-guarded-research.yml":"01adaba1a03d6627e4edf25627d96f8c21fb8691",".github/workflows/nova-evolution-guarded-research.yml":"220ab9b803b015bc52afb2100c0cae25cb7597ed"};
 const next={".github/workflows/nova-atr-guarded-research.yml":"6fad27ee0ba87d0f6efd386e7abd3f8a398662ef",".github/workflows/nova-evolution-guarded-research.yml":"d2b20e1e8e9ddd579120db1dcb8487c97e96b445"};
 function blob(path){const b=fs.readFileSync(path);return crypto.createHash("sha1").update("blob "+b.length+"\0").update(b).digest("hex");}
 for(const p of Object.keys(next))assert.equal(blob(p),next[p]);
 for(const set of [prior,next]){
  assert.equal(await verifyReceiver(async url=>{const path=url.slice("/contents/".length);return {type:"file",path,sha:set[path]||blob(path)};}),true);
 }
 assert.equal(await verifyReceiver(async url=>{const path=url.slice("/contents/".length);return {type:"file",path,sha:Object.hasOwn(next,path)?"unreviewed":blob(path)};}),false);
 for(const [at,wf,oldCron,newCron] of [["2026-12-17T12:11:00Z","nova-atr-guarded-research.yml","10 12 * * 1-5","10 21 * * 1-5"],["2026-12-17T12:26:00Z","nova-evolution-guarded-research.yml","25 12 * * 1-5","25 21 * * 1-5"]]){
  const path=".github/workflows/"+wf,src=fs.readFileSync(path,"utf8");
  assert.ok(src.includes("- cron: '"+newCron+"'\n      timezone: 'Asia/Seoul'"));
  assert.ok(!src.includes(oldCron));
  if(wf.includes("evolution"))assert.ok(src.includes("github.event.schedule == '"+newCron+"'"));
  const body={version:1,invocation_id:"i",trigger:{type:"schedule",id:"audit"},data:{scheduled_at:at}};
  const env={...ENV,NOVA_SRE_BACKUP_ENABLED:"1",NOVA_SRE_PRIMARY_AUDIT_ENABLED:"1",NOVA_SRE_AUDIT_TRIGGER_ID:"audit"};
  let sent=0;
  const invoke=sha=>backup(body,"i",{env,clock:()=>Date.parse(at)+1,request:async(url,opts)=>{
   const u=new URL(url),name=u.pathname.split("/").filter(Boolean).at(-1);
   if(opts.method==="POST"){sent++;return {status:204};}
   if(u.pathname.includes("/contents/"))return Response.json({type:"file",path,sha});
   if(u.pathname.endsWith("/runs"))return Response.json({total_count:0,workflow_runs:[]});
   return Response.json({state:"active",path:".github/workflows/"+name});
  }});
  assert.equal(await invoke(prior[path]),"DISPATCH_ACCEPTED_NOT_RESULT");
  assert.equal(await invoke(next[path]),"DISPATCH_ACCEPTED_NOT_RESULT");
  assert.equal(await invoke("unreviewed"),"REVIEW_REQUIRED");
  assert.equal(sent,2);
 }
});
