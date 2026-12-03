/* Device-local onboarding flags only; no tokens or new auth requests. */
'use strict';
(()=>{
  const KEY='nova-onboard-v2-seen', TOKEN_KEY='nova-onboard-v2-token-seen';
  const $=id=>document.getElementById(id);
  const read=k=>{try{return localStorage.getItem(k)}catch{return null}};
  const remember=()=>{try{localStorage.setItem(KEY,'1')}catch{}};
  // Version 2 explicitly introduces both guides to existing devices once.
  // Old completion flags and settings remain untouched; no credential migration.
  let finished=read(KEY)==='1',tokenAck=finished||read(TOKEN_KEY)==='1';
  let auth=null,ready=false,tokenShown=false,guideShown=false,manual=false,awaitingLogin=false;
  function acknowledgeToken(){tokenAck=true;if(!window.NOVA_PREVIEW_DATA){try{localStorage.setItem(TOKEN_KEY,'1')}catch{}}}
  function tokenLabels(){
    const connected=auth?.authenticated===true&&!manual;
    $('onboardTokenSettings').textContent=connected?'로그인 완료 · 다음 안내':'서버 접근 토큰 설정하기';
    $('onboardTokenLater').textContent=connected?'나중에 보기':'나중에 설정하기';
    $('onboardTokenStatus').textContent=connected?'이미 로그인되어 있습니다. 토큰을 다시 입력할 필요가 없습니다.':'';
    $('onboardTokenStatus').hidden=!connected;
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
    if(auth.token_required&&(!auth.authenticated||(!finished&&!tokenAck))){
      if(!tokenShown&&open('onboardToken')){tokenShown=true;manual=false;tokenLabels();}
      return;
    }
    if(auth.authenticated||!auth.token_required)guide();
  }
  function accept(status){
    if(!status||typeof status.authenticated!=='boolean'||typeof status.token_required!=='boolean')return;
    if(auth?.authenticated&&!status.authenticated)tokenShown=false;
    auth={authenticated:status.authenticated,token_required:status.token_required};
    if(awaitingLogin&&auth.authenticated){awaitingLogin=false;acknowledgeToken();}
    reconcile();
  }
  function skipToken(){
    close('onboardToken');tokenShown=true;
    if(!manual){acknowledgeToken();guide();}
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
    $('onboardTokenSettings').onclick=()=>{
      if(auth?.authenticated&&!manual){skipToken();return;}
      awaitingLogin=!manual;
      close('onboardToken');tokenShown=true;manual=false;
      const settings=$('settingsDialog');
      if(settings&&!settings.open){settings.showModal();$('tokenInput')?.focus();}
    };
    $('onboardGuideClose').onclick=()=>finishGuide(false);
    $('onboardGuideStart').onclick=()=>finishGuide(true);
    $('onboardGuideDetails').onclick=()=>{finishGuide(true);window.NOVAConnect?.openGuide?.();};
    $('onboardToken').addEventListener('cancel',e=>{e.preventDefault();skipToken();});
    $('onboardGuide').addEventListener('cancel',e=>{e.preventDefault();finishGuide(false);});
    $('settingsDialog')?.addEventListener('close',()=>{if(auth?.authenticated||auth&&!auth.token_required)reconcile();});
    $('showTokenGuide').onclick=()=>{if(open('onboardToken')){manual=true;tokenLabels();}};
    $('showQuickGuide').onclick=()=>guide(true);
    reconcile();
  }
  window.NOVAOnboarding={accept};
  document.addEventListener('DOMContentLoaded',init);
})();
