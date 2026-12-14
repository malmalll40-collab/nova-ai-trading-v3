'use strict';
const test=require('node:test'), assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const script=fs.readFileSync(path.join(__dirname,'..','static','candles.js'),'utf8');
const fn=script.slice(script.indexOf(' function chartDates('),script.indexOf(' function setStatus('));
const labels=vm.runInNewContext(fn+';chartDates');
const series={last_completed_daily:'2026-12-10'};
test('chart history and reconstructed signal day are labelled separately',()=>{
  const a={mode:'스윙',completed_session:{latest_completed_session:'2026-12-11'},daily_integrity:{session_reconstructed:true}};
  assert.equal(labels('1d',series,a),'가격차트 기준 완료봉 2026-12-10 · 신호 분석일 2026-12-11 (정규장 재구성)');
  assert.equal(labels('1w',series,a),'기간 자료 날짜 2026-12-10');
  assert.match(script,/chartDates\(timeframe,data,base\)/);
});
test('chart only data never substitute for a missing analysis date',()=>{
  assert.match(labels('1d',series,{mode:'스윙'}),/신호 분석일 미확인/);
  assert.doesNotMatch(labels('1d',series,{mode:'5분'}),/신호 분석일/);
});
