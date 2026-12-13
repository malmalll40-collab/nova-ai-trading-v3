'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const L=require('../static/paper_ledger.js');
const at='2026-12-09T13:39:00.000Z';
const a=()=>L.account(10000000,15,15,at);
const e=(type,price,qty,id='event-0001',symbol='005930.KS')=>({type,price,qty,id,symbol,at});
test('buy fees, manual mark, partial sell and exact final liquidation',()=>{
 let x=L.append(a(),e('buy',100000,10));
 let s=L.replay(x);assert.equal(s.cash,8998500);assert.equal(s.positions[0].basis,1001500);assert.equal(s.equity,9998500);
 x=L.append(x,e('mark',110000,0,'event-0002'));s=L.replay(x);assert.equal(s.unrealized,98500);
 x=L.append(x,e('sell',110000,4,'event-0003'));s=L.replay(x);assert.equal(s.realized,38740);assert.equal(s.positions[0].basis,600900);assert.equal(s.positions[0].qty,6);
 x=L.append(x,e('sell',110000,6,'event-0004'));s=L.replay(x);assert.equal(s.realized,96850);assert.equal(s.equity,10096850);assert.equal(s.positions.length,0);assert.equal(s.winPct,100);
});
test('weighted basis for multiple buys, whole-won allocation, multiple positions',()=>{
 let x=L.account(100000,0,0,at);
 x=L.append(x,e('buy',101,2));x=L.append(x,e('buy',102,1,'event-0002'));x=L.append(x,e('buy',50,10,'event-0003','000660.KS'));
 x=L.append(x,e('sell',103,1,'event-0004'));assert.equal(L.replay(x).realized,2);
 x=L.append(x,e('sell',103,2,'event-0005'));const s=L.replay(x);assert.equal(s.realized,5);assert.equal(s.positions.length,1);assert.equal(s.equity,100005);
});
test('reject insufficient cash, shorts, invalid quantities, duplicates, unknown mark',()=>{
 assert.throws(()=>L.append(a(),e('buy',100000000,10)),/CASH/);
 assert.throws(()=>L.append(a(),e('sell',100,1)),/SHARES/);
 assert.throws(()=>L.append(a(),e('buy',100,1.5)),/QUANTITY/);
 assert.throws(()=>L.append(a(),e('mark',100,0)),/POSITION/);
 const x=L.append(a(),e('buy',100,1));assert.throws(()=>L.append(x,e('buy',100,1)),/EVENT_ID/);
 assert.throws(()=>L.append(x,{...e('buy',100,1,'event-0002'),at:'2026-12-08T00:00:00.000Z'}),/TIME/);
 assert.throws(()=>L.append(x,e('buy',100,1,'event-0002','BAD')),/INPUT/);
});
test('persistent transaction reads latest under exclusive lock and rejects corrupted ledger',async()=>{
 const map=new Map(),store={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};
 let tail=Promise.resolve();const locks={request:(k,opt,fn)=>{assert.equal(k,L.KEY);assert.equal(opt.mode,'exclusive');const next=tail.then(fn);tail=next.catch(()=>{});return next;}};
 await L.transact(store,locks,old=>{assert.equal(old,null);return a();});
 await Promise.all([L.transact(store,locks,old=>L.append(old,e('buy',100,1))),L.transact(store,locks,old=>L.append(old,e('buy',100,2,'event-0002')))]);
 assert.equal(L.replay(L.load(store)).positions[0].qty,3);
 await assert.rejects(L.transact(store,null,()=>a()),/LOCK_UNAVAILABLE/);
 store.setItem(L.KEY,'broken');await assert.rejects(L.transact(store,locks,()=>a()));assert.equal(store.getItem(L.KEY),'broken');
});
test('storage failure never returns a successful transaction',async()=>{
 const store={getItem:()=>null,setItem:()=>{throw Error('quota');}};
 await assert.rejects(L.transact(store,{request:(k,o,fn)=>fn()},()=>a()),/quota/);
});

test('restore checks ledger and strips foreign metadata, empty-account only',async()=>{
 const original=L.append(a(),e('buy',100,1));
 const restored=L.restore(JSON.stringify({...original,unexpected:'private',events:original.events.map(x=>({...x,unexpected:'private'}))}));
 assert.deepEqual(restored,original);
 assert.throws(()=>L.restore(JSON.stringify({...original,events:[e('sell',100,1)]})),/SHARES/);
 const map=new Map(),store={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)},locks={request:(k,o,fn)=>fn()};
 const restore=old=>{if(old)throw Error('ACCOUNT_EXISTS');return restored;};
 await L.transact(store,locks,restore);await assert.rejects(L.transact(store,locks,restore),/ACCOUNT_EXISTS/);
 assert.deepEqual(L.load(store),original);
});
test('paper navigation is independent of stock analysis, PWA assets and no broker calls',()=>{
 const fs=require('node:fs'),read=p=>fs.readFileSync(require('node:path').join(__dirname,'..',p),'utf8');
 const html=read('static/index.html'),app=read('static/app.js'),sw=read('static/sw.js');
 assert.ok(html.includes('data-view="paper"')&&html.includes('data-guide-target="paper"'));
 assert.ok(html.indexOf('id="view-paper"')<html.indexOf('id="results"'));
 const showResults=require('node:vm').runInNewContext('('+app.match(/function showResults[^}]+}/)[0]+')',{latest:{symbol:'005930.KS'}});
 assert.equal(showResults('paper'),false);
 assert.equal(showResults('evolution'),false);
 assert.equal(showResults('backtest'),true);
 assert.ok(html.indexOf('/static/paper_ledger.js')<html.indexOf('/static/paper_account.js'));
 for(const asset of ['paper_ledger.js','paper_account.js','paper_account.css'])assert.ok(sw.includes('/static/'+asset));
 for(const path of ['static/paper_ledger.js','static/paper_account.js']){
  const code=read(path);assert.doesNotMatch(code,/\bfetch\s*\(|XMLHttpRequest|WebSocket|\/api\//);
 }
});
