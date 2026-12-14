const test=require('node:test'),assert=require('node:assert/strict');
const {lines}=require('../static/research_receipts.js');
function example(){
 return {orders_enabled:false,performance_verified:false,signal_authorized:false,asof:'2026-12-14T08:50:00+09:00',
 lanes:['atr','atr_down','evolution','breadth','paper','unified','rre'].map(key=>({key,state:'EMPTY',last:null,count:0}))};
}
test('candidate count distinct from missing evidence',()=>{
 const x=example();
 Object.assign(x.lanes[0],{count:1,last:'2026-12-14',state:'RECORDED',panel:800,eligible:460,candidates:0});
 Object.assign(x.lanes[3],{state:'UNAVAILABLE',count:null});
 assert.match(lines(x)[1],/저장 1건.*460\/800.*후보 0건/);
 assert.match(lines(x)[4],/조회 실패/);
 assert.doesNotMatch(lines(x)[4],/0건/);
 assert.match(lines(x)[5],/저장 0건/);
});
test('reject missing lanes and unauthorized claims',()=>{
 assert.throws(()=>lines({...example(),performance_verified:true}));
 const x=example();x.lanes[2]=x.lanes[1];assert.throws(()=>lines(x));
});

test('breadth coverage never guesses missing dates from an empty table',()=>{
 const x=example(), r=x.lanes[3];
 assert.match(lines(x)[4],/대조 불가/);
 r.coverage={due:4,missing:4,next_day:'2026-12-15'};
 assert.match(lines(x)[4],/누락 4회.*2026-12-15/);
 Object.assign(r,{state:'RECORDED',last:'2026-12-14',count:1});
 assert.doesNotMatch(lines(x)[4],/누락/);
 r.coverage.missing=3;
 assert.match(lines(x)[4],/저장 1건.*누락 3회/);
});
