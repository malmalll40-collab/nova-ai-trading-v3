import {handleBackup} from "./backup.mjs";
// Separate from the read-only srenight monitor. All dispatch gates default off.
// Independent dispatch bypasses cron only, not GitHub API or runners.
import {admissible,inspect} from "./index.mjs";
const REPO="malmalll40-collab/nova-ai-trading-v3";
const ROOT="https://api.github.com/repos/"+REPO;
const ROLE="nova_sre_night_claim_writer";
const PRIMARY={atr:"nova-atr-guarded-research.yml",evolution:"nova-evolution-guarded-research.yml"};
const RECEIVER_BLOBS={
 ".github/workflows/nova-atr-guarded-research.yml":"6fad27ee0ba87d0f6efd386e7abd3f8a398662ef",
 ".github/workflows/nova-evolution-guarded-research.yml":"d2b20e1e8e9ddd579120db1dcb8487c97e96b445",
 "nova_sre_independent_night.py":"eac691fc1c7a72f951fbc626f4cbfe5859d448e0",
 "nova_sre_night_audit.py":"a62f93992effd36224ef99aff3655f8e10ad1a25"
};
// Accept only the exact reviewed prior receiver bytes while main is switched.
const LEGACY_RECEIVER_BLOBS={
 ".github/workflows/nova-atr-guarded-research.yml":"01adaba1a03d6627e4edf25627d96f8c21fb8691",
 ".github/workflows/nova-evolution-guarded-research.yml":"220ab9b803b015bc52afb2100c0cae25cb7597ed"
};
const SAFETY={provider_calls:0,orders_enabled:false,signal_authorized:false,observation_write:false,automatic_retry:false,claim_release:false,independent_observation_verified:false};
const kstDay=d=>new Date(d.getTime()+9*3600000).toISOString().slice(0,10);
const PERMISSIONS=`SELECT rolcanlogin AND NOT(rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
             AND NOT EXISTS(SELECT 1 FROM pg_auth_members WHERE member=r.oid)
             AND has_schema_privilege(current_user,'nova_sre_night_v2','USAGE')
             AND NOT has_schema_privilege(current_user,'nova_sre_night_v2','CREATE')
             AND has_table_privilege(current_user,'nova_sre_night_v2.claim','SELECT')
             AND NOT has_any_column_privilege(current_user,'nova_sre_night_v2.claim','UPDATE')
             AND NOT has_table_privilege(current_user,'nova_sre_night_v2.claim','DELETE,TRUNCATE,TRIGGER,REFERENCES')
             AND (SELECT array_agg(attname::text ORDER BY attname::text) FROM pg_attribute WHERE attrelid='nova_sre_night_v2.claim'::regclass AND attnum>0 AND NOT attisdropped AND has_column_privilege(current_user,attrelid,attnum,'INSERT'))=ARRAY['day','lane']::text[]
             AND NOT EXISTS(SELECT 1 FROM pg_class t JOIN pg_namespace n ON n.oid=t.relnamespace WHERE n.nspname NOT IN ('pg_catalog','information_schema','nova_sre_night_v2') AND left(n.nspname,8)<>'pg_toast' AND t.relkind IN ('r','p','v','m','f') AND (has_table_privilege(current_user,t.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR has_any_column_privilege(current_user,t.oid,'SELECT,INSERT,UPDATE,REFERENCES')))
             FROM pg_roles r WHERE rolname=current_user`;
function parseDsn(dsn){
 const u=new URL(dsn);
 if(!["postgresql:","postgres:"].includes(u.protocol)||decodeURIComponent(u.username)!==ROLE||!u.password||u.pathname!=="/nova_research"||!/^ep-[a-z0-9-]+\.[a-z0-9-]+\.aws\.neon\.tech$/.test(u.hostname)||u.port&&u.port!=="5432"||u.hash||u.searchParams.get("sslmode")!=="verify-full"||[...u.searchParams.keys()].some(k=>k!=="sslmode")||u.searchParams.getAll("sslmode").length!==1)throw Error("CLAIM_CONFIG");
 return {host:u.hostname,port:5432,user:ROLE,password:decodeURIComponent(u.password),database:"nova_research",ssl:{rejectUnauthorized:true},connectionTimeoutMillis:5000,query_timeout:8000,statement_timeout:5000};
}
export async function claim(dsn,lane,now,makeClient){
 if(!Object.hasOwn(PRIMARY,lane))throw Error("LANE");
 const cfg=parseDsn(dsn);
 const client=makeClient?makeClient(cfg):new (await import("pg")).Client(cfg);
 let committed=false;
 try{
  await client.connect();
  await client.query("BEGIN");
  await client.query("SET LOCAL statement_timeout='5s'");
  await client.query("SET LOCAL lock_timeout='2s'");
  const identity=(await client.query("SELECT current_database() AS db,current_user AS role")).rows;
  if(identity.length!==1||identity[0].db!=="nova_research"||identity[0].role!==ROLE)throw Error("CLAIM_IDENTITY");
  const permissions=(await client.query("SELECT ("+PERMISSIONS+") AS allowed")).rows;
  if(permissions.length!==1||permissions[0].allowed!==true)throw Error("CLAIM_PERMISSIONS");
  const time=(await client.query("SELECT clock_timestamp() AS actual")).rows;
  if(time.length!==1)throw Error("CLAIM_CLOCK");
  const actual=new Date(time[0].actual);
  const local=new Date(actual.getTime()+9*3600000).toISOString();
  if(kstDay(actual)!==kstDay(now)||local.slice(11,16)<"22:40"||local.slice(11,16)>="23:20"||Math.abs(actual-now)>30000)throw Error("CLAIM_CLOCK");
  const rows=(await client.query("INSERT INTO nova_sre_night_v2.claim(day,lane) VALUES($1::date,$2) ON CONFLICT DO NOTHING RETURNING lane",[kstDay(actual),lane])).rows;
  if(rows.length>1||rows.length===1&&rows[0].lane!==lane)throw Error("CLAIM_RESULT");
  await client.query("COMMIT");committed=true;
  return rows.length===1;
 }finally{
  if(!committed)try{await client.query("ROLLBACK");}catch{}
  try{await client.end();}catch{}
 }
}
function api(token){
 let budget=150;
 const headers={Authorization:"Bearer "+token,Accept:"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"};
 return {
  get:async(path,query={})=>{
   if(--budget<0)throw Error("API_BUDGET");
   const res=await fetch(ROOT+path+"?"+new URLSearchParams(query),{headers,redirect:"error",signal:AbortSignal.timeout(8000)});
   if(!res.ok)throw Error("READ_FAILED");
   const data=await res.arrayBuffer();if(data.byteLength>4000000)throw Error("RESPONSE_CAP");
   return JSON.parse(new TextDecoder().decode(data));
  },
  send:async(lane,day)=>{
   if(!Object.hasOwn(PRIMARY,lane))throw Error("LANE");
   const res=await fetch(ROOT+"/actions/workflows/"+PRIMARY[lane]+"/dispatches",{method:"POST",headers:{...headers,"Content-Type":"application/json"},redirect:"error",signal:AbortSignal.timeout(8000),body:JSON.stringify({ref:"main",inputs:{mode:"outcomes",sre_day:day}})});
   return res.status===204;
  }
 };
}
export async function verifyReceiver(get){
 // Query current main before every claim and again before sending. No cache.
 for(const [path,sha] of Object.entries(RECEIVER_BLOBS)){
  const q=await get("/contents/"+path,{ref:"main"});
  if(q.type!=="file"||q.path!==path||(q.sha!==sha&&(!Object.hasOwn(LEGACY_RECEIVER_BLOBS,path)||q.sha!==LEGACY_RECEIVER_BLOBS[path])))return false;
 }
 return true;
}
export async function recover(lane,scheduled,{env=process.env,clock=()=>new Date(),observer,claimant=claim,sender,receiver}={}){
 if(!Object.hasOwn(PRIMARY,lane))throw Error("LANE");
 const now=clock(),out=(state,extra={})=>({lane,state,claim_written:false,dispatch_requested:false,...SAFETY,...extra});
 if(!admissible(scheduled,now))return out("OUTSIDE_REVIEWED_OCCURRENCE");
 if(env.NOVA_SRE_NIGHT_DISPATCH_ENABLED!=="1")return out("RECOVERY_DISABLED");
 const token=env.NOVA_SRE_NIGHT_ACTIONS_TOKEN,dsn=env.NOVA_SRE_NIGHT_CLAIM_DSN;
 if(!token||!dsn)return out("CREDENTIALS_NOT_READY");
 const a=api(token),scan=observer||((l,t)=>inspect(l,t,a.get,{conservative:true})),check=receiver||(()=>verifyReceiver(a.get)),send=sender||a.send;
 let state;
 try{
  if(!await check())return out("RECEIVER_NOT_REVIEWED");
  state=await scan(lane,clock());
  if(state!=="DRY_RUN_AUDIT_MISSING")return out(state);
  const fresh=clock();
  if(!admissible(scheduled,fresh))return out("WINDOW_CLOSED");
  if(!await claimant(dsn,lane,fresh))return out("DURABLE_CLAIM_EXISTS");
 }catch{return out("READ_OR_CLAIM_UNCONFIRMED",{claim_written:null});}
 try{
  if(!admissible(scheduled,clock()))return out("CLAIMED_WINDOW_CLOSED",{claim_written:true});
  if(!await check())return out("CLAIMED_RECEIVER_CHANGED",{claim_written:true});
  state=await scan(lane,clock());
  if(state!=="DRY_RUN_AUDIT_MISSING")return out("CLAIMED_"+state,{claim_written:true});
  if(!admissible(scheduled,clock()))return out("CLAIMED_WINDOW_CLOSED",{claim_written:true});
  const accepted=await send(lane,kstDay(now));
  return out(accepted===true?"DISPATCH_ACCEPTED_NOT_AUDIT":"DISPATCH_UNCONFIRMED",{claim_written:true,dispatch_requested:true});
 }catch{return out("CLAIMED_RESULT_UNCONFIRMED",{claim_written:true,dispatch_requested:null});}
}
export async function handleRecovery(request,{env=process.env,clock=()=>new Date(),...deps}={}){
 const header=request.headers.get("x-neon-trigger-invocation-id");
 if(request.method!=="POST"||new URL(request.url).pathname!=="/"||!header)return new Response(null,{status:401});
 const reply=q=>{console.log(JSON.stringify(q));return Response.json(q);};
 try{
  const b=await request.json();
  // The edge strips client-supplied Neon headers. Also bind the exact trigger.
  if(b.version!==1||b.invocation_id!==header||b.trigger?.type!=="schedule"||!env.NOVA_SRE_RECOVERY_TRIGGER_ID||b.trigger.id!==env.NOVA_SRE_RECOVERY_TRIGGER_ID||typeof b.data?.scheduled_at!=="string")return reply({state:"TRIGGER_IDENTITY_HOLD",...SAFETY});
  const scheduled=new Date(b.data.scheduled_at);
  if(!admissible(scheduled,clock()))return reply({state:"OUTSIDE_REVIEWED_OCCURRENCE",...SAFETY});
  const reports={};
  for(const lane of Object.keys(PRIMARY))reports[lane]=await recover(lane,scheduled,{env,clock,...deps});
  return reply({state:"RECOVERY_REVIEW",reports,...SAFETY});
 }catch{return reply({state:"RECOVERY_UNCONFIRMED",...SAFETY});}
}

// Authenticated cloud preflight: no INSERT, no dispatch, no provider API.
// Never include driver messages, connection parameters, or arbitrary error codes in logs.
export function preflightReason(e){
 const allowed=["CLAIM_CONFIG","PREFLIGHT_IDENTITY","PREFLIGHT_PERMISSIONS","PREFLIGHT_CLOCK","TLS_NOT_VERIFIED"];
 if(allowed.includes(e?.message))return e.message;
 const codes=["ERR_MODULE_NOT_FOUND","MODULE_NOT_FOUND","ENOTFOUND","ECONNREFUSED","ETIMEDOUT","ECONNRESET","EAI_AGAIN","ERR_TLS_CERT_ALTNAME_INVALID","UNABLE_TO_VERIFY_LEAF_SIGNATURE","SELF_SIGNED_CERT_IN_CHAIN","28P01","28000","42501","42703","42601","42P01","57014","08P01"];
 if(codes.includes(e?.code))return e.code;
 if(e?.message==="timeout expired"||e?.message==="Connection terminated due to connection timeout")return "CONNECT_TIMEOUT";
 return "UNCLASSIFIED";
}
export async function preflightDb(dsn,makeClient){
 const cfg=parseDsn(dsn),client=makeClient?makeClient(cfg):new (await import("pg")).Client(cfg);
 try{
  await client.connect();
  if(client.connection?.stream?.encrypted!==true||client.connection?.stream?.authorized!==true)throw Error("TLS_NOT_VERIFIED");
  await client.query("BEGIN READ ONLY");
  await client.query("SET LOCAL statement_timeout='5s'");
  const identity=(await client.query("SELECT current_database() AS db,current_user AS role,current_setting('transaction_read_only') AS ro")).rows;
  if(identity.length!==1||identity[0].db!=="nova_research"||identity[0].role!==ROLE||identity[0].ro!=="on")throw Error("PREFLIGHT_IDENTITY");
  const permissions=(await client.query("SELECT ("+PERMISSIONS+") AS allowed")).rows;
  if(permissions.length!==1||permissions[0].allowed!==true)throw Error("PREFLIGHT_PERMISSIONS");
  const result=(await client.query("SELECT clock_timestamp() AS actual")).rows;
  if(result.length!==1||!Number.isFinite(new Date(result[0].actual).getTime())||Math.abs(Date.now()-new Date(result[0].actual))>30000)throw Error("PREFLIGHT_CLOCK");
  await client.query("ROLLBACK");
  return true;
 }finally{try{await client.end();}catch{}}
}
export async function handlePreflight(request,{env=process.env,clock=()=>new Date(),checkReceiver,checkDb=preflightDb}={}){
 const header=request.headers.get("x-neon-trigger-invocation-id");
 if(request.method!=="POST"||new URL(request.url).pathname!=="/preflight"||!header)return new Response(null,{status:401});
 const out=(state,extra={})=>{const q={state,...SAFETY,db_write:false,dispatch_requested:false,...extra};console.log(JSON.stringify(q));return Response.json(q);};
 try{
  const b=await request.json(),at=env.NOVA_SRE_PREFLIGHT_SCHEDULED_AT;
  if(b.version!==1||b.invocation_id!==header||b.trigger?.type!=="schedule"||!env.NOVA_SRE_PREFLIGHT_TRIGGER_ID||b.trigger.id!==env.NOVA_SRE_PREFLIGHT_TRIGGER_ID||typeof b.data?.scheduled_at!=="string"||!at)return out("PREFLIGHT_TRIGGER_HOLD");
  const scheduled=new Date(b.data.scheduled_at),expected=new Date(at),now=clock();
  if(!Number.isFinite(+scheduled)||!Number.isFinite(+expected)||+scheduled!==+expected||+now<+scheduled||+now-+scheduled>=15*60000)return out("PREFLIGHT_WINDOW_HOLD");
  if(env.NOVA_SRE_NIGHT_DISPATCH_ENABLED!=="0")return out("PREFLIGHT_DISPATCH_NOT_DISABLED");
  const token=env.NOVA_SRE_NIGHT_ACTIONS_TOKEN,dsn=env.NOVA_SRE_NIGHT_CLAIM_DSN;
  if(!token||!dsn)return out("PREFLIGHT_CREDENTIALS_MISSING");
  const check=checkReceiver||(()=>verifyReceiver(api(token).get));
  let receiverOk=false;
  try{receiverOk=await check()===true;}catch{return out("PREFLIGHT_GITHUB_UNCONFIRMED");}
  if(!receiverOk)return out("PREFLIGHT_RECEIVER_MISMATCH");
  try{
   if(await checkDb(dsn)!==true)return out("PREFLIGHT_DB_UNCONFIRMED",{github_read_verified:true});
  }catch(err){return out("PREFLIGHT_DB_UNCONFIRMED",{github_read_verified:true,reason:preflightReason(err)});}
  return out("PREFLIGHT_OK",{github_read_verified:true,db_tls_verified:true,db_permissions_verified:true,scheduled_at:scheduled.toISOString(),github_write_verified:false});
 }catch{return out("PREFLIGHT_UNCONFIRMED");}
}
export default {fetch:request=>new URL(request.url).pathname==="/backup"?handleBackup(request):new URL(request.url).pathname==="/preflight"?handlePreflight(request):handleRecovery(request)};
