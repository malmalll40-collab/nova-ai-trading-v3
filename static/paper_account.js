/* Manual simulation only. No fetch, API call, credentials or order submission. */
'use strict';
(()=>{
  const L=window.NOVAPaperLedger,by=id=>document.getElementById(id);
  if(!L||!by('view-paper'))return;
  const fmt=n=>Math.round(n).toLocaleString('ko-KR')+'원';
  const pct=n=>Number.isFinite(n)?(n>=0?'+':'')+n.toFixed(2)+'%':'—';
  const errors={CAPITAL:'원금은 10만원~1조원 범위입니다.',COST:'가정 비용은 0~100bp입니다.',INPUT:'종목코드와 양의 정수 가격을 확인하세요.',QUANTITY:'수량은 1~1,000,000주입니다.',CASH:'가상 예수금이 부족합니다.',SHARES:'보유 수량이 부족합니다.',POSITION:'보유 종목만 평가할 수 있습니다.',TIME:'기기 시간이 이전 기록보다 앞섭니다.',EVENT_LIMIT:'기록 한도에 도달했습니다. 먼저 백업하세요.',LOCK_UNAVAILABLE:'이 브라우저에서는 안전한 저장을 지원하지 않습니다. 읽기만 가능합니다.',STORAGE:'기록 저장을 확인하지 못했습니다. 다시 열어 확인하세요.',ACCOUNT_EXISTS:'이미 생성된 가상 계좌입니다.',NO_ACCOUNT:'먼저 가상 계좌를 생성하세요.'};
  const set=(id,v)=>{by(id).textContent=v;};
  const status=(s,bad=false)=>{set('paperStatus',s);by('paperStatus').classList.toggle('paper-error',bad);};
  const err=e=>status(errors[e?.message]||'기록을 읽거나 저장할 수 없습니다. 기존 자료를 덮어쓰지 않습니다.',true);
  const row=(table,values)=>{const tr=document.createElement('tr');for(const val of values){const td=document.createElement('td');td.textContent=String(val);tr.append(td);}table.append(tr);return tr;};
  const writable=()=>!window.NOVA_PREVIEW_DATA&&typeof navigator.locks?.request==='function'&&typeof crypto.randomUUID==='function';
  let busy=false;
  function render(){
    try{
      const a=L.load(localStorage),s=a?L.replay(a):null;
      by('paperSetup').hidden=!!a;by('paperAccount').hidden=!a;
      by('paperCreate').disabled=busy||!writable();
      by('paperRestore').disabled=busy||!writable();
      by('paperExecute').disabled=busy||!writable();
      if(!a){if(!writable())status('이 환경에서는 기록을 생성할 수 없습니다.',true);return;}
      set('paperCapital',fmt(a.capital));set('paperCash',fmt(s.cash));set('paperEquity',fmt(s.equity));set('paperReturn',pct(s.returnPct));
      set('paperRealized',fmt(s.realized));set('paperUnrealized',fmt(s.unrealized));
      set('paperCost',fmt(s.fees));set('paperWin',s.winPct===null?'—':s.winPct.toFixed(1)+'% ('+s.sells+'회 매도)');
      set('paperRates','매수 '+a.buyBps+'bp · 매도 '+a.sellBps+'bp · 가정 비용 포함');
      set('paperCount',a.events.length+' / '+L.MAX_EVENTS+'개 기록');
      const positions=by('paperPositions'),history=by('paperHistory');
      positions.replaceChildren();history.replaceChildren();
      for(const p of s.positions){
        const tr=row(positions,[p.symbol,p.qty.toLocaleString('ko-KR'),fmt(p.average),fmt(p.mark),fmt(p.value),fmt(p.unrealized),p.markSource==='manual_mark'?'수동 평가':'가상 체결가',new Date(p.markAt).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})]);
        const td=document.createElement('td'),b=document.createElement('button');b.type='button';b.className='secondary-button';b.textContent='선택';b.onclick=()=>{by('paperSymbol').value=p.symbol;by('paperPrice').value=String(p.mark);by('paperQty').value=String(p.qty);by('paperType').value='sell';syncType();};td.append(b);tr.append(td);
      }
      for(const e of s.history.slice(-100).reverse())row(history,[new Date(e.at).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'}),e.symbol,{buy:'가상 매수',sell:'가상 매도',mark:'수동 평가'}[e.type],e.type==='mark'?'—':e.qty,fmt(e.price),fmt(e.fee),e.realized===null?'—':fmt(e.realized)]);
      set('paperEmptyPositions',s.positions.length?'':'보유 종목 없음');
      set('paperEmptyHistory',s.history.length?'':'매매·평가 기록 없음');
      if(!writable())status('이 환경에서는 기록을 수정할 수 없습니다.',true);
    }catch(e){by('paperSetup').hidden=true;by('paperAccount').hidden=true;err(e);}
  }
  async function change(fn,message){
    if(busy||!writable())return;
    busy=true;render();
    try{await L.transact(localStorage,navigator.locks,fn);status(message);}
    catch(e){err(e);}
    finally{busy=false;render();}
  }
  const number=id=>Number(by(id).value);
  by('paperCreateForm').addEventListener('submit',e=>{
    e.preventDefault();const cap=number('paperInitial'),buy=number('paperBuyBps'),sell=number('paperSellBps');
    void change(old=>{if(old)throw Error('ACCOUNT_EXISTS');return L.account(cap,buy,sell,new Date().toISOString());},'가상 계좌를 생성했습니다.');
  });
  function syncType(){const mark=by('paperType').value==='mark';by('paperQtyWrap').hidden=mark;by('paperQty').disabled=mark;by('paperExecute').textContent=mark?'수동 평가 기록':'가상 체결 기록';}
  by('paperType').addEventListener('change',syncType);
  by('paperTradeForm').addEventListener('submit',e=>{
    e.preventDefault();
    const type=by('paperType').value,symbol=by('paperSymbol').value.trim().toUpperCase(),qty=type==='mark'?0:number('paperQty'),price=number('paperPrice');
    if(!L.symbolOk(symbol)||!Number.isSafeInteger(price)||price<=0){err(Error('INPUT'));return;}
    if(!window.confirm(symbol+' · '+({buy:'가상 매수',sell:'가상 매도',mark:'수동 평가'}[type])+' · '+(type==='mark'?'':qty+'주 · ')+fmt(price)+'\n실제 거래나 실시간 체결이 아닙니다. 기록할까요?'))return;
    void change(old=>{if(!old)throw Error('NO_ACCOUNT');return L.append(old,{id:crypto.randomUUID(),at:new Date().toISOString(),type,symbol,qty,price});},'가상 기록을 저장했습니다. 실제 주문은 전송되지 않았습니다.');
  });
  by('paperUseAnalysis').addEventListener('click',()=>{
    const q=window.NOVAConnect?.paperContext?.();
    if(!q){status('검증된 완료봉 분석이 없습니다. 종목과 가격을 직접 입력하세요.',true);return;}
    by('paperSymbol').value=q.symbol;by('paperPrice').value=String(q.reference);
    status(q.symbol+' · '+q.day+' 완료봉 참고가 '+fmt(q.reference)+'를 입력했습니다. 현재 체결가가 아니므로 가격을 확인하세요.');
  });
  by('paperExport').addEventListener('click',()=>{
    try{const a=L.load(localStorage);if(!a)throw Error('NO_ACCOUNT');
      const url=URL.createObjectURL(new Blob([JSON.stringify(a,null,2)],{type:'application/json'}));
      const link=document.createElement('a');link.href=url;link.download='nova-paper-account-v1.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){err(e);}
  });
  by('paperRestore').addEventListener('change',async()=>{
    const field=by('paperRestore'),file=field.files?.[0];field.value='';
    if(!file||busy||!writable())return;
    try{
      if(file.size>1000000)throw Error('LEDGER');
      const candidate=L.restore(await file.text());
      if(!window.confirm('백업 기록 '+candidate.events.length+'개를 빈 가상 계좌에 복원할까요? 기존 계좌는 덮어쓰지 않습니다.'))return;
      void change(old=>{if(old)throw Error('ACCOUNT_EXISTS');return candidate;},'가상 계좌 백업을 복원했습니다.');
    }catch(e){err(e);}
  });
  window.addEventListener('storage',e=>{if(e.key===L.KEY||e.key===null)render();});
  window.NOVAPaper={render};syncType();render();
})();
