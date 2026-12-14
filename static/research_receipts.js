/* Explicit aggregate read. No polling or provider requests. */
(()=>{
  'use strict';
  const labels={atr:'ATR',atr_down:'하락장 ATR',evolution:'자기진화',breadth:'시장 상승 비율',paper:'모의투자 진입',unified:'통합 미래 연구',rre:'RRE'};
  function lines(x){
    if(x?.orders_enabled!==false||x.signal_authorized!==false||x.performance_verified!==false||
       !Array.isArray(x.lanes)||x.lanes.length!==7||new Set(x.lanes.map(r=>r.key)).size!==7||
       !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+09:00$/.test(x.asof))throw Error('scope');
    const day=s=>typeof s==='string'&&/^\d{4}-\d\d-\d\d$/.test(s);
    const count=n=>Number.isSafeInteger(n)&&n>=0;
    const rows=x.lanes.map(r=>{
      if(!Object.hasOwn(labels,r.key))throw Error('lane');
      const name=labels[r.key]+' · ';
      if(r.state==='UNAVAILABLE')return name+'조회 실패 · 건수 미확인';
      if(r.state==='INVALID')return name+'최근 기록 검증 실패';
      if(r.key==='breadth'&&count(r.count)&&(
          (r.state==='EMPTY'&&!r.count&&r.last===null)||
          (r.state==='RECORDED'&&r.count>0&&day(r.last)))){
        const c=r.coverage;
        const label=name+'저장 '+r.count+'건'+(r.last?' · 최근 '+r.last:'');
        if(!c||!count(c.due)||c.due>60||!count(c.missing)||c.due!==r.count+c.missing||
           !(c.next_day===null||day(c.next_day)))return label+' · 관측 일정 대조 불가';
        return label+' · 관측 기한 도래 '+c.due+'회 · 기록 누락 '+c.missing+'회'+
          (c.next_day?' · 다음 관측일 '+c.next_day:'');
      }
      if(r.state==='EMPTY'&&r.count===0&&r.last===null){
        let note='자료 부족';
        const cal=x.calendar||{};
        if(r.key==='evolution'&&day(cal.evolution_next))note='관측 대상일 '+cal.evolution_next;
        if(r.key==='rre'&&day(cal.rre_first_entry))note='첫 관측 가능일 '+cal.rre_first_entry;
        if(r.key==='unified'&&day(cal.unified_first_entry))note='첫 진입 가능일 '+cal.unified_first_entry+' 이후 5거래일 평가';
        if(r.key==='paper')note='관측 후보와 검증된 호가 필요';
        return name+'저장 0건 · '+note;
      }
      if(r.state!=='RECORDED'||!count(r.count)||!r.count||!day(r.last))throw Error('record');
      let summary=name+'저장 '+r.count+'건 · 최근 '+r.last;
      if(['atr','atr_down'].includes(r.key)){
        if(![r.eligible,r.panel,r.candidates].every(count)||r.candidates>r.eligible||r.eligible>r.panel||!r.panel)throw Error('panel');
        summary+=' · 이력 충족 '+r.eligible+'/'+r.panel+' · 후보 '+r.candidates+'건';
      }
      return summary;
    });
    return [x.asof.slice(0,16).replace('T',' ')+' KST 기준 · 최대 60초 캐시',...rows];
  }
  if(typeof module!=='undefined')module.exports={lines};
  if(typeof document==='undefined')return;
  const btn=document.getElementById('receiptRefresh'),out=document.getElementById('receiptStatus');
  if(!btn||!out)return;
  let active=null;
  function clear(){active?.abort();active=null;btn.disabled=false;out.replaceChildren();}
  btn.onclick=async()=>{
    if(active)return;
    if(window.NOVA_PREVIEW_DATA){out.textContent='체험판에서는 실측 자료를 조회하지 않습니다.';return;}
    const c=active=new AbortController();
    const slow=setTimeout(()=>{
      if(active===c)out.textContent='저장 내역을 확인하고 있습니다. 응답이 지연되고 있습니다.';
    },6000);
    const timer=setTimeout(()=>c.abort(),26000);
    btn.disabled=true;out.textContent='저장 내역 확인 중…';
    try{
      const headers={},token=sessionStorage.getItem('nova3-token');
      if(token)headers.Authorization='Bearer '+token;
      const r=await fetch('/api/research/receipt-summary',{headers,cache:'no-store',credentials:'same-origin',redirect:'error',signal:c.signal});
      if(active!==c)return;
      if(!r.ok){out.textContent=r.status===401?'로그인이 필요합니다.':r.status===429?'조회가 많습니다. 잠시 후 다시 확인하세요.':'연구 기록 조회 실패 · 건수 미확인';return;}
      const rows=lines(await r.json());if(active!==c)return;
      out.replaceChildren(...rows.map(s=>{const p=document.createElement('p');p.textContent=s;return p;}));
    }catch{
      if(active===c)out.textContent=c.signal.aborted?
        '연구 기록 조회 시간 초과 · 건수 미확인. 잠시 후 다시 조회하세요.':
        '연구 기록 확인 실패 · 건수 미확인';
    }
    finally{clearTimeout(slow);clearTimeout(timer);if(active===c){active=null;btn.disabled=false;}}
  };
  window.addEventListener('pagehide',clear);
  document.getElementById('logoutButton')?.addEventListener('click',clear);
})();
