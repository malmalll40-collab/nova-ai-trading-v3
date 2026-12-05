/* Explicit read-only ETF information request. No stock scans or automatic polling. */
'use strict';
(()=>{
 const $=id=>document.getElementById(id);
 function node(tag,value,cls){const e=document.createElement(tag);e.textContent=value;if(cls)e.className=cls;return e;}
 function fmt(d){return typeof d==='string'&&/^\d{8}$/.test(d)?d.replace(/^(\d{4})(\d{2})(\d{2})$/,'$1-$2-$3'):'미확인';}
 function number(v,unit=''){if(typeof v!=='string'||! /^-?\d+(\.\d+)?$/.test(v))return '미확인';const [a,b]=v.split('.');return a.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(b?'.'+b:'')+unit;}
 let busy=false;
 async function load(){
   if(busy)return;
   const status=$('aaeEtfStatus'),box=$('aaeEtfResults'),btn=$('aaeEtfLoad');
   box.replaceChildren();if(window.NOVA_PREVIEW_DATA){status.textContent='체험판에서는 실제 ETF 자료를 조회하지 않습니다.';return;}
   busy=true;btn.disabled=true;status.textContent='저장된 ETF 자료 확인 중…';
   const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),20000);
   try{
     const headers={};try{const token=sessionStorage.getItem('nova3-token');if(token)headers.Authorization='Bearer '+token;}catch{}
     const q=$('aaeEtfQuery').value.trim();
     const r=await fetch('/api/research/etf-info?'+new URLSearchParams({query:q}),{headers,credentials:'same-origin',cache:'no-store',signal:controller.signal});
     if(!r.ok){status.textContent=r.status===401?'로그인 필요 · 상단 연결 설정을 확인하세요.':'ETF 자료 상태 확인 실패';return;}
     const p=await r.json();
     if(p.version!=='NOVA-AAE-ETF-INFO-V1'||p.orders_enabled!==false||p.recommendations_available!==false||!Array.isArray(p.rows)||!Array.isArray(p.missing_days)||!['DATA_NOT_READY','RECOMMENDATION_NOT_VALIDATED'].includes(p.state))throw Error('invalid');
     box.append(node('p','과거 자료 확보 '+fmt(p.historical_archive_through)+' · 서버 최신 저장 '+(p.search_available?fmt(p.latest_etf_day):'미수집')+' · 최신 공개 대상 '+fmt(p.latest_eligible_day)+' · 누락 '+p.missing_days.length+'거래일','note'));
     if(p.state==='DATA_NOT_READY'){status.textContent='ETF 최신 자료 미준비 · 추천 0건을 의미하지 않습니다.';return;}
     status.textContent='ETF 정보 조회 가능 · 매수 전략 미검증 · 추천 순위 제외';
     if(!q){box.append(node('p','종목명 또는 코드를 입력해 저장된 일봉 정보를 조회하세요.','note'));return;}
     if(p.payload_verified!==true)throw Error('unverified');
     if(!p.rows.length)box.append(node('p','저장된 기준일 자료에서 일치 종목 없음 · 매수 신호 판단 아님','note'));
     for(const x of p.rows){
       if(!/^[0-9A-Z]{6}$/.test(x.code)||typeof x.name!=='string'||x.recommendation!==null||x.company_financial_score!==null)throw Error('invalid row');
       const card=node('article','','recommend-card');card.append(node('strong',x.name,'recommend-name'),node('p',x.code+' · ETF · '+fmt(p.latest_etf_day),'recommend-meta'));
       const values=[['종가',number(x.close,'원')],['NAV',number(x.nav,'원')],['괴리율 (종가/NAV)',number(x.premium_pct,'%')],['순자산총액',number(x.net_assets,'원')],['거래대금',number(x.turnover,'원')],['상장좌수',number(x.listed_units,'좌')],['기초지수',x.index_name||'미확인'],['기초지수 값',number(x.index_close)]];
       for(const [k,v] of values)card.append(node('p',k+' · '+v,'recommend-meta'));
       card.append(node('p','상품 유형 미검증 · 기업 재무 점수 해당 없음 · 공시 원문은 아래 공식 사이트에서 확인','note'));
       card.append(newsLink(x.name,'상품명 관련 뉴스 검색'));
       if(typeof x.index_name==='string'&&x.index_name.trim())card.append(newsLink(x.index_name,'기초지수 관련 뉴스 검색'));
       box.append(card);
     }
   }catch(e){box.replaceChildren();status.textContent=e.name==='AbortError'?'ETF 조회 시간 초과':'ETF 조회 검증 실패';}
   finally{clearTimeout(timer);busy=false;btn.disabled=false;}
 }
 function newsUrl(term){
   const q=String(term||'').trim().slice(0,60);
   if(!q)return null;
   const url=new URL('https://search.naver.com/search.naver');
   url.searchParams.set('where','news');url.searchParams.set('query',q+' ETF');
   return url.href;
 }
 function newsLink(term,label){
   const a=node('a',label+' ↗','secondary-button');
   a.href=newsUrl(term);a.target='_blank';a.rel='noopener noreferrer';return a;
 }
 function openNews(){
   const status=$('aaeEtfNewsStatus'),url=newsUrl($('aaeEtfNewsQuery').value);
   if(!url){status.textContent='상품명 또는 기초지수를 입력하세요.';return;}
   window.open(url,'_blank','noopener,noreferrer');
   status.textContent='외부 뉴스 검색 요청 · 기사 수신 및 연관성 미검증';
 }
 function init(){if(!$('aaeEtfLoad'))return;
   $('aaeEtfNewsOpen').onclick=openNews;
   $('aaeEtfNewsQuery').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();openNews();}});
$('aaeEtfLoad').onclick=load;$('aaeEtfQuery').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();void load();}});}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
