// Neon Functions adapter, read-only trial. No DB credentials, no dispatch.
// Deploy only in an independently verified Free organization.
const REPO="malmalll40-collab/nova-ai-trading-v3";
const ROOT="https://api.github.com/repos/"+REPO;
const PRIMARY={atr:"nova-atr-guarded-research.yml",evolution:"nova-evolution-guarded-research.yml"};
const BACKUP="nova-sre-night-audit.yml";
const ACTIVE=["queued","in_progress","waiting","requested","pending"];
// Exact remaining December cohort from cloud_runner.EXPECTED. No 2027 inference.
export const DAYS=new Set("20261211 20261214 20261215 20261216 20261217 20261218 20261221 20261222 20261223 20261224 20261228 20261229 20261230".split(" "));
const safety={provider_calls:0,orders_enabled:false,db_write:false,dispatch_requested:false,signal_authorized:false};
function kst(t){if(!Number.isFinite(t.getTime()))throw Error("CLOCK");return new Date(t.getTime()+9*3600000).toISOString();}
function page(q,k){if(!Array.isArray(q[k])||!Number.isInteger(q.total_count)||q.total_count!==q[k].length||q.total_count>100)throw Error("INCOMPLETE_PAGE");return q[k];}
export function admissible(scheduled,now){
 const s=kst(scheduled),n=kst(now);
 return DAYS.has(n.slice(0,10).replaceAll("-",""))&&s.slice(0,10)===n.slice(0,10)&&s.slice(11,16)==="22:40"&&n.slice(11,16)>="22:40"&&n.slice(11,16)<"23:20"&&now>=scheduled;
}
export async function inspect(lane,now,get,{conservative=false}={}){
 const day=kst(now).slice(0,10),target="nova-sre-"+lane+"-night-"+day.replaceAll("-","");
 const start=new Date(Date.parse(day+"T00:00:00+09:00")-86400000).toISOString();
 const ids=new Set();
 for(const wf of [PRIMARY[lane],BACKUP]){
  const base="/actions/workflows/"+wf;
  const m=await get(base,{});
  if(m.state!=="active"||m.path!==".github/workflows/"+wf)return "WORKFLOW_UNAVAILABLE";
  for(const status of ACTIVE){
   const p=await get(base+"/runs",{branch:"main",status,per_page:1});
   if(!Number.isInteger(p.total_count)||p.total_count<0)throw Error("ACTIVE_INVENTORY");
   if(p.total_count)return "ACTIVE_RUN_HOLD";
  }
  for(const run of page(await get(base+"/runs",{branch:"main",created:">="+start,per_page:100}),"workflow_runs")){
   if(!Number.isSafeInteger(run.id)||run.id<=0||run.head_branch!=="main"||run.head_repository?.full_name!==REPO||!["schedule","workflow_dispatch","workflow_run"].includes(run.event))throw Error("RUN_IDENTITY");
   if(run.status!=="completed")return "ACTIVE_RUN_HOLD";
   if(conservative||run.conclusion==="success")ids.add(run.id);
  }
 }
 for(const id of ids){
  const a=page(await get("/actions/runs/"+id+"/artifacts",{per_page:100}),"artifacts");
  if(a.some(x=>x.name===target&&x.expired===false))return "AUDIT_RECEIPT_METADATA_EXISTS";
 }
 return "DRY_RUN_AUDIT_MISSING";
}
function getter(token){
 // Public repository only. Share the budget/cache across both lane scans.
 let remaining=45;
 const cache=new Map();
 return async(path,query)=>{
  const url=ROOT+path+"?"+new URLSearchParams(query);
  if(cache.has(url))return cache.get(url);
  if(remaining--<=0)throw Error("API_BUDGET");
  const headers={Accept:"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"};
  if(token)headers.Authorization="Bearer "+token;
  const response=await fetch(url,{method:"GET",redirect:"error",headers,signal:AbortSignal.timeout(10000)});
  if(!response.ok)throw Error("ACTIONS_READ_FAILED");
  const buf=await response.arrayBuffer();
  if(buf.byteLength>4000000)throw Error("RESPONSE_CAP");
  const q=JSON.parse(new TextDecoder().decode(buf));
  cache.set(url,q);return q;
 };
}
export async function handle(request,{env=process.env,clock=()=>new Date(),get}={}){
 const out=(state,extra={})=>{const q={state,...safety,...extra};console.log(JSON.stringify(q));return Response.json(q);};
 if(request.method!=="POST"||new URL(request.url).pathname!=="/"||!request.headers.get("x-neon-trigger-invocation-id"))return new Response(null,{status:401});
 try{
  const body=await request.json();
  if(typeof body.data?.scheduled_at!=="string")return out("INVALID_OCCURRENCE");
  const now=clock();
  if(!admissible(new Date(body.data.scheduled_at),now))return out("OUTSIDE_REVIEWED_OCCURRENCE");
  if(env.NOVA_SRE_NEON_READ_ENABLED!=="1")return out("DRY_RUN_DISABLED");
  const token=env.NOVA_SRE_NIGHT_READ_TOKEN;
  if(!token&&env.NOVA_SRE_PUBLIC_READ_ENABLED!=="1")return out("READ_CREDENTIAL_NOT_READY");
  const read=get||getter(token);
  const reports={};
  for(const lane of Object.keys(PRIMARY)){
   if(!admissible(new Date(body.data.scheduled_at),clock()))return out("WINDOW_CLOSED", {reports});
   reports[lane]=await inspect(lane,now,read);
  }
  const q={state:"READ_ONLY_REVIEW",scheduled_at:body.data.scheduled_at,reports};
  return out(q.state,{scheduled_at:q.scheduled_at,reports});
 }catch{return out("READ_UNCONFIRMED");}
}
export default {fetch:request=>handle(request)};
