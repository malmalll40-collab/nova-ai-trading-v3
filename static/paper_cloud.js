/* Explicit owner-only virtual account. Credentials and pending ID live only in memory.
   No automatic refresh, provider traffic, or browser-local account mutation. */
'use strict';
(()=>{
  const $=id=>document.getElementById(id);
  if(!$('paperCloudConnect'))return;
  let secret='',busy=false,rev=0,controller=null,state=null,pending=null;
  const owner=$('evolutionOwner'),evolution=$('view-evolution');
  const money=x=>Math.round(x).toLocaleString('ko-KR')+'원';
  const msg=x=>{$('paperCloudStatus').textContent=x;};
  const text=(id,x)=>{$(id).textContent=x;};
  const row=(id,values)=>{const tr=document.createElement('tr');for(const x of values){const td=document.createElement('td');td.textContent=String(x);tr.append(td);}$(id).append(tr);};
  const errors={PAPER_DISABLED:'클라우드 기능이 아직 활성화되지 않았습니다.',PAPER_NOT_CONFIGURED:'서버 인증 설정이 필요합니다.',PAPER_OWNER_REQUIRED:'소유자 토큰을 확인하세요.',PAPER_STORAGE_UNAVAILABLE:'서버 저장 연결을 확인할 수 없습니다.',VERSION_CONFLICT:'다른 기기에서 기록이 변경됐습니다. 새로고침이 필요합니다.',IDEMPOTENCY_CONFLICT:'거래 ID 충돌입니다. 기록을 확인하세요.',CASH:'가상 예수금 부족',SHARES:'보유 수량 부족',POSITION:'보유 종목 없음',ACCOUNT_EXISTS:'계좌가 이미 있습니다. 다시 연결하세요.'};
  function controls(){
    $('paperCloudOpen').disabled=busy||!!pending||!!window.NOVA_PREVIEW_DATA;
    $('paperCloudLock').hidden=!secret;
    $('paperCloudRefresh').disabled=busy||!!pending;
    if($('paperLeagueSync'))$('paperLeagueSync').disabled=busy||!!pending||!secret||!!window.NOVA_PREVIEW_DATA;
    if($('paperEvolutionSync'))$('paperEvolutionSync').disabled=busy||!!pending||!owner||owner.value.length<32||!!window.NOVA_PREVIEW_DATA;
    $('paperCloudSubmit').disabled=busy||!!pending||!state;
    $('paperCloudRetry').hidden=!pending;
    $('paperCloudRetry').disabled=busy;
    $('paperCloudCreate').querySelector('button').disabled=busy;
  }
  function clear(){
    rev++;controller?.abort();controller=null;secret='';pending=null;state=null;busy=false;
    if(owner)owner.value='';
    $('paperCloudToken').value='';$('paperCloudConnect').hidden=false;
    $('paperCloudCreate').hidden=true;$('paperCloudAccount').hidden=true;
    $('paperCloudPositions').replaceChildren();$('paperCloudHistory').replaceChildren();
    for(const id of ['paperCloudCash','paperCloudEquity','paperCloudReturn','paperCloudRealized','paperCloudUnrealized','paperCloudFees','paperCloudVersion'])text(id,'—');
    window.dispatchEvent(new Event('nova-paper-scorecard-clear'));
    window.dispatchEvent(new Event('nova-paper-evolution-lock'));
    controls();
  }
  function valid(s){return s&&s.virtual_only===true&&s.orders_enabled===false&&Number.isSafeInteger(s.version)&&['cash','equity','realized','unrealized','fees','return_pct'].every(k=>Number.isFinite(s[k]))&&s.positions&&typeof s.positions==='object';}
  function show(s,events=null){
    if(!valid(s))throw Error('INVALID_RESPONSE');
    state=s;
    $('paperCloudCreate').hidden=true;$('paperCloudAccount').hidden=false;
    for(const [id,key] of [['paperCloudCash','cash'],['paperCloudEquity','equity'],['paperCloudRealized','realized'],['paperCloudUnrealized','unrealized'],['paperCloudFees','fees']])text(id,money(s[key]));
    text('paperCloudReturn',s.return_pct.toFixed(2)+'%');text('paperCloudVersion','서버 기록 '+s.version+'건 · 마지막 응답 기준');
    $('paperCloudPositions').replaceChildren();
    for(const [sym,p] of Object.entries(s.positions)){row('paperCloudPositions',[sym,p.qty,money(p.basis/p.qty),money(p.mark),money(p.mark*p.qty-p.basis)]);}
    $('paperCloudHistory').replaceChildren();
    if(Array.isArray(events))for(const e of [...events].reverse())row('paperCloudHistory',[new Date(e.at).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'}),e.symbol,{buy:'가상 매수',sell:'가상 매도',mark:'수동 평가'}[e.kind]||'기록',e.qty,money(e.price)]);
    else row('paperCloudHistory',['기록 새로고침 필요','—','—','—','—']);
  }
  async function request(path,body,credential=secret){
    if(!credential||busy||window.NOVA_PREVIEW_DATA)return null;
    const generation=rev;controller=new AbortController();busy=true;controls();
    try{
      const headers={'X-Nova-Paper-Token':credential};let shared='';
      try{shared=sessionStorage.getItem('nova3-token')||'';}catch{}
      if(shared)headers.Authorization='Bearer '+shared;
      if(body)headers['Content-Type']='application/json';
      const r=await fetch('/api/paper-cloud/'+path,{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined,credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal});
      let j;try{j=await r.json();}catch{throw Error('INVALID_RESPONSE');}
      if(generation!==rev)return null;
      return {status:r.status,ok:r.ok,data:j,code:typeof j?.detail==='string'?j.detail:''};
    }catch{if(generation===rev)msg('통신 결과 미확인 · 거래 기록을 확인하세요.');return null;}
    finally{if(generation===rev){busy=false;controller=null;controls();}}
  }
  function reject(r){
    if(!r)return;
    if(r.status===401){clear();msg('NOVA 로그인 또는 모의투자 소유자 토큰을 확인하세요.');return;}
    msg(errors[r.code]||'서버 요청이 거절됐습니다. 연결 상태와 기록을 확인하세요.');
  }
  async function refresh(){
    const r=await request('account');if(!r)return;
    if(r.ok&&r.data?.virtual_only===true&&r.data?.orders_enabled===false){
      try{show(r.data.state,r.data.recent_events);msg('서버 계좌 조회 완료');}catch{state=null;msg('서버 응답 검증 실패');}
    }else if(r.status===404&&r.code==='NO_ACCOUNT'){
      state=null;$('paperCloudAccount').hidden=true;$('paperCloudCreate').hidden=false;msg('전용 가상 계좌가 없습니다. 원금을 설정해 생성하세요.');
    }else{state=null;$('paperCloudAccount').hidden=true;$('paperCloudCreate').hidden=true;reject(r);}
    controls();
  }
  $('paperCloudConnect').addEventListener('submit',e=>{
    e.preventDefault();if(busy||window.NOVA_PREVIEW_DATA)return;
    const v=$('paperCloudToken').value;clear();if(v.length<32||v.length>256){msg('토큰 길이를 확인하세요.');return;}
    secret=v;$('paperCloudConnect').hidden=true;controls();void refresh();
  });
  $('paperCloudLock').onclick=()=>{if(pending&&!confirm('거래 응답이 미확인 상태입니다. 잠근 뒤 다시 연결하여 서버 기록을 확인하세요. 잠글까요?'))return;clear();msg('잠금 완료 · 다시 연결하세요.');};
  $('paperCloudRefresh').onclick=()=>{if(!pending)void refresh();};
  $('paperCloudCreate').addEventListener('submit',async e=>{
    e.preventDefault();if(busy||!secret)return;
    if(!confirm('별도 서버 가상 계좌를 생성할까요? 브라우저 기록은 이동하지 않습니다.'))return;
    const r=await request('account',{capital:Number($('paperCloudCapitalInput').value),buy_bps:Number($('paperCloudBuyBps').value),sell_bps:Number($('paperCloudSellBps').value)});
    if(r?.ok){try{show(r.data);msg('서버 가상 계좌 생성 완료');}catch{msg('응답 미확인 · 다시 연결하세요.');}}
    else{reject(r);$('paperCloudCreate').hidden=true;$('paperCloudConnect').hidden=false;}
    controls();
  });
  const sync=()=>{const mark=$('paperCloudKind').value==='mark';$('paperCloudQtyWrap').hidden=mark;$('paperCloudQty').disabled=mark;};
  $('paperCloudKind').onchange=sync;
  async function submit(){
    if(!pending||busy)return;
    const r=await request('event',pending);
    if(!r){controls();return;}
    if(r.ok){try{show(r.data);pending=null;msg('가상 기록 저장 완료 · 최근 기록은 새로고침하세요.');}catch{msg('응답 미확인 · 동일 거래 ID로 확인하세요.');}}
    else if(r.status===409||r.status===422){pending=null;state=null;reject(r);}
    else if(r.status===401){reject(r);}
    else{reject(r);msg('거래 결과 미확인 · 동일 ID 재시도 또는 잠금 후 기록을 확인하세요.');}
    controls();
  }
  $('paperCloudTrade').addEventListener('submit',e=>{
    e.preventDefault();if(!state||pending||busy||!secret)return;
    const kind=$('paperCloudKind').value,symbol=$('paperCloudSymbol').value.trim().toUpperCase(),price=Number($('paperCloudPrice').value),qty=kind==='mark'?0:Number($('paperCloudQty').value);
    if(!/^\d{6}\.K[SQ]$/.test(symbol)||!Number.isSafeInteger(price)||price<=0||!Number.isSafeInteger(qty)||(kind!=='mark'&&qty<=0)){msg('입력값을 확인하세요.');return;}
    if(!confirm(symbol+' '+kind+' '+qty+'주 '+money(price)+' · 실제 주문 없음. 서버 가상 기록을 저장할까요?'))return;
    pending={expected_version:state.version,event_id:crypto.randomUUID(),kind,symbol,qty,price};controls();void submit();
  });
  $('paperCloudRetry').onclick=()=>void submit();
  if($('paperLeagueSync'))$('paperLeagueSync').onclick=async()=>{
    if(!secret||busy||pending)return;
    const status=$('paperLeagueSyncStatus'),generation=rev;
    status.textContent='서버 연구 결과 조회 중';
    const r=await request('scorecard');if(generation!==rev)return;
    if(!r){status.textContent='조회 실패';return;}
    if(!r.ok){reject(r);status.textContent='소유자 인증 또는 연결 확인 필요';return;}
    if(r.data?.state==='ARTIFACT_READY'&&r.data.virtual_only===true&&r.data.orders_enabled===false){
      window.dispatchEvent(new CustomEvent('nova-paper-scorecard',{detail:r.data}));
    }else{
      status.textContent=({SYNC_DISABLED:'자동 연구 결과 연결 미활성화',SYNC_NOT_CONFIGURED:'서버 연구 조회 인증 설정 필요',NO_RESEARCH_ARTIFACT:'사용 가능한 연구 결과 없음',SYNC_UNAVAILABLE:'연구 결과 조회 실패'})[r.data?.state]||'응답 검증 실패';
    }
  };

  // A separate one-shot read never unlocks the account or reuses its credentials.
  owner?.addEventListener('input',controls);
  if(evolution)new MutationObserver(()=>{
    if(!evolution.hidden)return;
    if(owner)owner.value='';
    if(!secret){rev++;controller?.abort();controller=null;busy=false;}
    window.dispatchEvent(new Event('nova-paper-evolution-lock'));
    controls();
  }).observe(evolution,{attributes:true,attributeFilter:['hidden']});
  if($('paperEvolutionSync'))$('paperEvolutionSync').onclick=async()=>{
    if(!owner||evolution?.hidden!==false||secret||busy||pending||window.NOVA_PREVIEW_DATA)return;
    const kind=$('paperEvolutionKind').value;if(!['feedback','registry','exit','risk'].includes(kind))return;
    const credential=owner.value;owner.value='';controls();
    if(credential.length<32||credential.length>256)return;
    const generation=rev,requestId=crypto.randomUUID();
    window.dispatchEvent(new CustomEvent('nova-paper-evolution-start',{detail:{requestId,kind}}));
    const r=await request('evolution/'+kind,undefined,credential);if(generation!==rev||evolution.hidden)return;
    window.dispatchEvent(new CustomEvent('nova-paper-evolution-result',{detail:{requestId,kind,data:r?.ok?r.data:null}}));
    if(r&&!r.ok)text('paperEvolutionSyncStatus',errors[r.code]||'연구 조회 실패 · 로그인 및 연결 상태 확인');
  };
  // Clear private information when leaving the page or logging out. No background requests.
  window.addEventListener('pagehide',clear);
  $('logoutButton')?.addEventListener('click',()=>{clear();msg('클라우드 계좌 잠금');});
  new MutationObserver(()=>{if($('view-paper').hidden&&secret){clear();msg('메뉴 이동 · 클라우드 계좌 잠금');}}).observe($('view-paper'),{attributes:true,attributeFilter:['hidden']});
  sync();controls();
})();
