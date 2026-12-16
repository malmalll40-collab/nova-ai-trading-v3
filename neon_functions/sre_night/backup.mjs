// Independent UTC schedules, exact KST slots. Existing workflows own all writes.
// An accepted request is never counted as an observation or a collection.
import {DAYS,inspect} from "./index.mjs";
const repo="malmalll40-collab/nova-ai-trading-v3";
const root="https://api.github.com/repos/"+repo;
const archive=["daily-krx-archive.yml","37d41b3701f78250a2eabbc77e4e6e5c87d35712"];
const slots=new Map([
 ["08:03",["ARCHIVE",...archive]],
 ["08:23",["ARCHIVE",...archive]],
 ["19:31",["EVENING",...archive]],
 ["08:41",["OBSERVE","nova-evolution-guarded-research.yml","d2b20e1e8e9ddd579120db1dcb8487c97e96b445"]],
 ["08:46",["OBSERVE","nova-atr-guarded-research.yml","6fad27ee0ba87d0f6efd386e7abd3f8a398662ef"]],
 ["11:36",["ETF","aae-etf-daily.yml","24f1ca4db9fcca0aa08f604854cc32987088db07"]],
 // Independent read-only primary audit delivery. Keep 22:40 durable recovery separate.
 ["21:11",["AUDIT","nova-atr-guarded-research.yml","6fad27ee0ba87d0f6efd386e7abd3f8a398662ef"]],
 ["21:26",["AUDIT","nova-evolution-guarded-research.yml","d2b20e1e8e9ddd579120db1dcb8487c97e96b445"]]
]);
// Exactly the reviewed old and new primary receiver bytes during migration.
const LEGACY_PRIMARY_BLOBS={
 "nova-atr-guarded-research.yml":"01adaba1a03d6627e4edf25627d96f8c21fb8691",
 "nova-evolution-guarded-research.yml":"220ab9b803b015bc52afb2100c0cae25cb7597ed"
};
function approvedBlob(wf,actual,expected){
 return actual===expected || (Object.hasOwn(LEGACY_PRIMARY_BLOBS,wf)&&actual===LEGACY_PRIMARY_BLOBS[wf]);
}
export async function backup(body,header,{env=process.env,clock=Date.now,request=fetch}={}){
 if(!header||body?.invocation_id!==header||body.version!==1||body.trigger?.type!=="schedule"||
    typeof body.data?.scheduled_at!=="string")return "IDENTITY_HOLD";
 const ts=Date.parse(body.data.scheduled_at);
 const fresh=()=>Number.isFinite(ts)&&clock()>=ts&&clock()-ts<120000;
 if(!fresh()||ts%60000!==0)return "TIME_HOLD";
 const local=new Date(ts+9*3600000).toISOString();
 const target=slots.get(local.slice(11,16));
 if(!target||!DAYS.has(local.slice(0,10).replaceAll("-","")))return "SESSION_HOLD";
 const [kind,wf,sha]=target;
 const id=env["NOVA_SRE_"+kind+"_TRIGGER_ID"];
 if(!id||body.trigger.id!==id)return "TRIGGER_HOLD";
 const token=env.NOVA_SRE_NIGHT_ACTIONS_TOKEN;
 if(env.NOVA_SRE_BACKUP_ENABLED!=="1"||!token)return "DISABLED";
 if(kind==="AUDIT"&&env.NOVA_SRE_PRIMARY_AUDIT_ENABLED!=="1")return "AUDIT_DISABLED";
 const req=async(path,params={})=>request(root+path,{
   redirect:"error",signal:AbortSignal.timeout(6000),
   headers:{Authorization:"Bearer "+token,Accept:"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json"},...params
 });
 const read=async path=>{const r=await req(path);if(!r.ok)throw Error("LOOKUP");return r.json();};
 const base="/actions/workflows/"+wf;
 const meta=await read(base);
 if(meta.state!=="active"||meta.path!==".github/workflows/"+wf)return "WORKFLOW_HOLD";
 const file=await read("/contents/"+meta.path+"?ref=main");
 if(file.type!=="file"||!approvedBlob(wf,file.sha,sha)||file.path!==meta.path)return "REVIEW_REQUIRED";
 const list=await read(base+"/runs?branch=main&per_page=100&created="+encodeURIComponent(">="+new Date(ts-86400000).toISOString()));
 if(!Array.isArray(list.workflow_runs)||list.total_count!==list.workflow_runs.length)return "INVENTORY_HOLD";
 for(const r of list.workflow_runs){
   if(r.head_repository?.full_name!==repo||r.head_branch!=="main"||!Number.isFinite(Date.parse(r.created_at)))return "INVENTORY_HOLD";
   if(r.status!=="completed")return "ACTIVE_HOLD";
   if(Date.parse(r.created_at)>=ts-60000&&["workflow_dispatch","schedule"].includes(r.event))return "SLOT_ALREADY_DELIVERED";
 }
 if(!fresh())return "TIME_HOLD";
 if(kind==="AUDIT"){
   const lane=wf.includes("evolution")?"evolution":"atr";
   // A successful job or dispatch alone is not a receipt. Scan the same
   // narrowly scoped workflow inventory as existing nightly recovery.
   let budget=100;
   const get=(path,query={})=>{if(!fresh()||--budget<0)throw Error("AUDIT_BUDGET");return read(path+"?"+new URLSearchParams(query));};
   const state=await inspect(lane,new Date(clock()),get,{conservative:true});
   if(state!=="DRY_RUN_AUDIT_MISSING")return state;
   // Re-read the current pinned receiver and slot inventory after the scan.
   // Concurrent receiver jobs share the existing workflow concurrency group.
   const current=await read("/contents/"+meta.path+"?ref=main");
   if(current.type!=="file"||!approvedBlob(wf,current.sha,sha)||current.path!==meta.path)return "REVIEW_REQUIRED";
   const freshList=await read(base+"/runs?branch=main&per_page=100&created="+encodeURIComponent(">="+new Date(ts-86400000).toISOString()));
   if(!Array.isArray(freshList.workflow_runs)||freshList.total_count!==freshList.workflow_runs.length)return "INVENTORY_HOLD";
   for(const r of freshList.workflow_runs){
     if(r.head_repository?.full_name!==repo||r.head_branch!=="main"||!Number.isFinite(Date.parse(r.created_at)))return "INVENTORY_HOLD";
     if(r.status!=="completed")return "ACTIVE_HOLD";
     if(Date.parse(r.created_at)>=ts-60000&&["workflow_dispatch","schedule"].includes(r.event))return "SLOT_ALREADY_DELIVERED";
   }
   if(!fresh())return "TIME_HOLD";
 }
 const inputs={backup_epoch:String(ts/1000)};
 if(kind==="OBSERVE")inputs.mode="observe";
 if(kind==="AUDIT")inputs.mode="outcomes";
 const result=await req(base+"/dispatches",{method:"POST",body:JSON.stringify({ref:"main",inputs})});
 return result.status===204||result.status===200?"DISPATCH_ACCEPTED_NOT_RESULT":"DELIVERY_UNCONFIRMED";
}
export async function handleBackup(request){
 const id=request.headers.get("x-neon-trigger-invocation-id");
 if(request.method!=="POST"||!id)return new Response(null,{status:401});
 let state="DELIVERY_UNCONFIRMED";
 try{state=await backup(await request.json(),id);}catch{}
 const report={state,orders_enabled:false,automatic_retry:false};
 console.log(JSON.stringify(report));return Response.json(report);
}
