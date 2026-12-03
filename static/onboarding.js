/* Device-local onboarding flags only; no tokens or new auth requests. */
'use strict';
(()=>{
  const KEY='nova-onboard-v1-seen';
  const $=id=>document.getElementById(id);
  const read=k=>{try{return localStorage.getItem(k)}catch{return null}};
  const remember=()=>{try{localStorage.setItem(KEY,'1')}catch{}};
  // Captured before app.js migrates the settings of a new browser.
  const marker=read(KEY),legacy=marker===null&&read('nova3-config')!==null;
  if(marker===null&&!window.NOVA_PREVIEW_DATA){try{localStorage.setItem(KEY,legacy?'1':'new')}catch{}}
  let finished=marker==='1'||legacy,auth=null,ready=false,tokenShown=false,guideShown=false,manual=false;
  function close(id){const d=$(id);if(d?.open)d.close();}
  function open(id){const d=$(id);if(!d||d.open||$('settingsDialog')?.open||$('onboardToken')?.open||$('onboardGuide')?.open)return false;d.showModal();return true;}
  function guide(force=false){
    if(force){const shown=open('onboardGuide');if(shown)manual=true;return shown;}
    if(!finished&&!guideShown&&open('onboardGuide')){guideShown=true;manual=false;}
  }
  function reconcile(){
    if(!ready||window.NOVA_PREVIEW_DATA||!auth||$('settingsDialog')?.open)return;
    if(auth.token_required&&!auth.authenticated){
      if(!tokenShown&&open('onboardToken'))tokenShown=true;
      return;
    }
    if(auth.authenticated||!auth.token_required){close('onboardToken');guide();}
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
    $('onboardTokenSettings').onclick=()=>{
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
    $('showTokenGuide').onclick=()=>{if(open('onboardToken'))manual=true;};
    $('showQuickGuide').onclick=()=>guide(true);
    reconcile();
  }
  window.NOVAOnboarding={accept};
  document.addEventListener('DOMContentLoaded',init);
})();
