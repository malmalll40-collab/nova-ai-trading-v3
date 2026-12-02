'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),test=require('node:test');
test('read-only status deadline aborts and releases timer',()=>{
 const original=fs.readFileSync('static/recommendations.js','utf8');
 const source=original.replace('window.NOVAScanner={onViewChange,load:fetchState};','window.NOVAScanner={statusDeadline};');
 let fire,cleared=false;
 const ctx={window:{addEventListener(){}},document:{readyState:'loading'},AbortController,setTimeout:(fn,ms)=>{assert.equal(ms,15000);fire=fn;return 7;},clearTimeout:id=>{assert.equal(id,7);cleared=true;}};
 vm.runInNewContext(source,ctx);
 const d=ctx.window.NOVAScanner.statusDeadline();
 assert.equal(d.signal.aborted,false);fire();assert.equal(d.signal.aborted,true);d.close();assert.equal(cleared,true);
});
test('operational status shares a single inflight request; unknown state blocks restart',async()=>{
 const nodes=new Map(),handlers={};let resolveFetch,calls=0;
 const doc={hidden:false,addEventListener(){},getElementById(id){if(!nodes.has(id))nodes.set(id,{disabled:false,textContent:'',addEventListener(type,cb){handlers[id+type]=cb;}});return nodes.get(id);}};
 const ctx={document:doc,AbortController,setTimeout:()=>1,clearTimeout(){},fetch:()=>{calls++;return new Promise(r=>{resolveFetch=r;});}};
 vm.runInNewContext(fs.readFileSync('static/ops_diagnostics.js','utf8'),ctx);
 handlers.opsDiagStatusclick();handlers.opsDiagStatusclick();
 assert.equal(calls,1);resolveFetch({ok:false});
 await new Promise(r=>setImmediate(r));
 assert.equal(nodes.get('opsDiagRun').disabled,true);
 assert.match(nodes.get('opsDiagResult').textContent,/미확인/);
});
