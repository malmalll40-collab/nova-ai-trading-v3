const {test,before}=require("node:test");
const assert=require("node:assert/strict");
let handle,admissible,inspect;
before(async()=>{({handle,admissible,inspect}=await import("../neon_functions/sre_night/index.mjs"));});
const now=new Date("2026-12-14T13:45:00Z"),scheduled="2026-12-14T13:40:00Z";
const request=(header=true,s=scheduled)=>new Request("https://example.invalid/",{method:"POST",headers:{"content-type":"application/json",...(header?{"x-neon-trigger-invocation-id":"fixture"}:{})},body:JSON.stringify({data:{scheduled_at:s}})});
const opt={clock:()=>now,env:{NOVA_SRE_NEON_READ_ENABLED:"1",NOVA_SRE_NIGHT_READ_TOKEN:"fixture"}};
test("trigger-only, disabled default and date gate",async()=>{
 const fail=()=>{throw Error("unexpected IO")};
 assert.equal((await handle(request(false),{...opt,get:fail})).status,401);
 assert.equal((await (await handle(request(),{...opt,env:{},get:fail})).json()).state,"DRY_RUN_DISABLED");
 assert.equal((await (await handle(request(true,"2026-12-11T13:40:00Z"),{...opt,get:fail})).json()).state,"OUTSIDE_REVIEWED_OCCURRENCE");
 assert.equal(admissible(new Date("2026-12-25T13:40:00Z"),new Date("2026-12-25T13:45:00Z")),false);
 assert.equal(admissible(new Date(scheduled),new Date("2026-12-14T14:20:00Z")),false);
});
test("active run hold and missing receipt",async()=>{
 const get=async(p,q)=>p.endsWith("/runs")?q.status?{total_count:0}:{total_count:0,workflow_runs:[]}:{state:"active",path:".github/workflows/"+p.split("/").at(-1)};
 const r=await (await handle(request(),{...opt,get})).json();
 assert.equal(r.reports.atr,"DRY_RUN_AUDIT_MISSING");
 assert.equal(r.reports.evolution,"DRY_RUN_AUDIT_MISSING");
 assert.equal(r.dispatch_requested,false);
 assert.equal(await inspect("atr",now,async(p,q)=>q.status?{total_count:1}:get(p,q)),"ACTIVE_RUN_HOLD");
});
test("incomplete inventory and expired receipt never authorize anything",async()=>{
 const bad=async(p,q)=>p.endsWith("/runs")?q.status?{total_count:0}:{total_count:2,workflow_runs:[]}:{state:"active",path:".github/workflows/"+p.split("/").at(-1)};
 const q=await (await handle(request(),{...opt,get:bad})).json();
 assert.equal(q.state,"READ_UNCONFIRMED");assert.equal(q.db_write,false);
 const get=async(p,q)=>p.endsWith("/artifacts")?{total_count:1,artifacts:[{name:"nova-sre-atr-night-20261214",expired:true}]}:p.endsWith("/runs")?q.status?{total_count:0}:{total_count:1,workflow_runs:[{id:123,head_branch:"main",head_repository:{full_name:"malmalll40-collab/nova-ai-trading-v3"},event:"schedule",status:"completed",conclusion:"success"}]}:{state:"active",path:".github/workflows/"+p.split("/").at(-1)};
 assert.equal(await inspect("atr",now,get),"DRY_RUN_AUDIT_MISSING");
});

test("public anonymous read is explicit opt-in; no credentials needed",async()=>{
 const env={NOVA_SRE_NEON_READ_ENABLED:"1"};
 const get=async(p,q)=>p.endsWith("/runs")?q.status?{total_count:0}:{total_count:0,workflow_runs:[]}:{state:"active",path:".github/workflows/"+p.split("/").at(-1)};
 assert.equal((await (await handle(request(),{...opt,env,get})).json()).state,"READ_CREDENTIAL_NOT_READY");
 const q=await (await handle(request(),{...opt,env:{...env,NOVA_SRE_PUBLIC_READ_ENABLED:"1"},get})).json();
 assert.equal(q.state,"READ_ONLY_REVIEW");
 assert.equal(q.reports.atr,"DRY_RUN_AUDIT_MISSING");
 assert.equal(q.dispatch_requested,false);
});

test("recovery treats receipt in a failed completed run as a hold",async()=>{
 const get=async(p,q)=>p.endsWith("/artifacts")?{total_count:1,artifacts:[{name:"nova-sre-atr-night-20261214",expired:false}]}:p.endsWith("/runs")?q.status?{total_count:0}:{total_count:1,workflow_runs:[{id:123,head_branch:"main",head_repository:{full_name:"malmalll40-collab/nova-ai-trading-v3"},event:"schedule",status:"completed",conclusion:"failure"}]}:{state:"active",path:".github/workflows/"+p.split("/").at(-1)};
 assert.equal(await inspect("atr",now,get,{conservative:true}),"AUDIT_RECEIPT_METADATA_EXISTS");
});
