/* Device-local onboarding flags only; no tokens or new auth requests. */
'use strict';
(()=>{
  const KEY='nova-onboard-v2-seen', TOKEN_KEY='nova-token-guide-hidden-until-v1';
  const DAY_MS=24*60*60*1000;
  const $=id=>document.getElementById(id);
  const read=k=>{try{return localStorage.getItem(k)}catch{return null}};
  const remember=()=>{try{localStorage.setItem(KEY,'1')}catch{}};
  // Quick-guide completion is independent of the recurring token guide.
  // Ignore old permanent token acknowledgements; only a bounded snooze is valid.
  let finished=read(KEY)==='1';
  let hiddenUntil=Number(read(TOKEN_KEY))||0;
  function tokenHidden(){const remaining=hiddenUntil-Date.now();return remaining>0&&remaining<=DAY_MS;}
  function setTokenHidden(checked){
    hiddenUntil=checked?Date.now()+DAY_MS:0;
    if(window.NOVA_PREVIEW_DATA)return;
    try{if(checked)localStorage.setItem(TOKEN_KEY,String(hiddenUntil));else localStorage.removeItem(TOKEN_KEY);}catch{}
  }
  let auth=null,ready=false,tokenShown=false,guideShown=false,manual=false;
  function tokenLabels(){
    const connected=auth?.authenticated===true&&auth?.token_required===true;
    const intro=$('onboardTokenIntro');
    intro.textContent=connected?'현재 로그인 상태입니다. 바로 NOVA를 이용하거나 서버 접근 토큰 설정을 확인할 수 있습니다.':'실제 주식 분석 서비스를 이용하려면 서버 접근 토큰을 등록해 주세요.';
    $('onboardTokenSteps').hidden=connected;
    $('onboardTokenOpenSettings').hidden=!connected;
    $('onboardTokenSettings').textContent=connected?(finished||guideShown||manual?'NOVA 이용하기':'로그인 완료 · 다음 안내'):'서버 접근 토큰 설정하기';
    $('onboardTokenLater').textContent=connected?'닫기':'나중에 설정하기';
    $('onboardTokenStatus').textContent=connected?'이미 로그인되어 있습니다. 토큰을 다시 입력할 필요가 없습니다.':'';
    $('onboardTokenStatus').hidden=!connected;
  }
  function openToken(force=false){
    if(!open('onboardToken'))return false;
    manual=force;
    $('onboardTokenDay').checked=tokenHidden();
    tokenLabels();return true;
  }
  function close(id){const d=$(id);if(d?.open)d.close();}
  function open(id){const d=$(id);if(!d||d.open||$('settingsDialog')?.open||$('onboardToken')?.open||$('onboardGuide')?.open)return false;d.showModal();return true;}
  function guide(force=false){
    if(force){const shown=open('onboardGuide');if(shown)manual=true;return shown;}
    if(!finished&&!guideShown&&open('onboardGuide')){guideShown=true;manual=false;}
  }
  function reconcile(){
    if(!ready||window.NOVA_PREVIEW_DATA||!auth||$('settingsDialog')?.open)return;
    if($('onboardToken')?.open){tokenLabels();return;}
    if(auth.token_required&&!tokenShown&&!tokenHidden()){
      if(openToken())tokenShown=true;
      return;
    }
    if(auth.authenticated||!auth.token_required)guide();
  }
  function accept(status){
    if(!status||typeof status.authenticated!=='boolean'||typeof status.token_required!=='boolean')return;
    if(auth?.authenticated&&!status.authenticated)tokenShown=false;
    auth={authenticated:status.authenticated,token_required:status.token_required};
    reconcile();
  }
  function skipToken(){
    close('onboardToken');tokenShown=true;
    if(!manual)guide();
    manual=false;
  }
  function finishGuide(confirmed){
    if(confirmed||$('onboardGuideNever')?.checked){finished=true;remember();}
    guideShown=true;manual=false;close('onboardGuide');
  }
  function init(){
    if(!$('onboardToken')||!$('onboardGuide'))return;
    ready=true;
    $('onboardTokenClose').onclick=skipToken;
    $('onboardTokenLater').onclick=skipToken;
    $('onboardTokenDay').onchange=()=>setTokenHidden($('onboardTokenDay').checked);
    function openSettings(){
      close('onboardToken');tokenShown=true;manual=false;
      const settings=$('settingsDialog');
      if(settings&&!settings.open){settings.showModal();$('tokenInput')?.focus();}
    }
    $('onboardTokenSettings').onclick=()=>{
      if(auth?.authenticated&&auth?.token_required){skipToken();return;}
      openSettings();
    };
    $('onboardTokenOpenSettings').onclick=openSettings;
    $('onboardGuideClose').onclick=()=>finishGuide(false);
    $('onboardGuideStart').onclick=()=>finishGuide(true);
    $('onboardGuideDetails').onclick=()=>{finishGuide(true);window.NOVAConnect?.openGuide?.();};
    $('onboardToken').addEventListener('cancel',e=>{e.preventDefault();skipToken();});
    $('onboardGuide').addEventListener('cancel',e=>{e.preventDefault();finishGuide(false);});
    $('settingsDialog')?.addEventListener('close',()=>{if(auth?.authenticated||auth&&!auth.token_required)reconcile();});
    $('showTokenGuide').onclick=()=>openToken(true);
    $('showQuickGuide').onclick=()=>guide(true);
    reconcile();
  }
  window.NOVAOnboarding={accept};
  document.addEventListener('DOMContentLoaded',init);
})();
