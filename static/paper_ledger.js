/* Browser-local, manual virtual KRW ledger. No requests or broker interfaces. */
'use strict';
(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;
  else root.NOVAPaperLedger=api;
})(typeof globalThis==='object'?globalThis:this,function(){
  const KEY='nova-paper-account-v1', MAX_EVENTS=2000, MAX_MONEY=1000000000000;
  const symbolOk=s=>typeof s==='string'&&/^\d{6}\.K[SQ]$/.test(s);
  const integer=(v,min,max)=>Number.isSafeInteger(v)&&v>=min&&v<=max;
  function need(ok,code){if(!ok)throw Error(code);}
  const timestamp=s=>typeof s==='string'&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString()===s;
  const cost=(n,bps)=>Number((BigInt(n)*BigInt(bps)+9999n)/10000n);
  function account(capital,buyBps,sellBps,at){
    need(integer(capital,100000,MAX_MONEY),'CAPITAL');need(integer(buyBps,0,100)&&integer(sellBps,0,100),'COST');
    need(timestamp(at),'TIME');
    return {version:1,capital,buyBps,sellBps,createdAt:at,events:[]};
  }
  function replay(a){
    need(a&&a.version===1&&Array.isArray(a.events)&&a.events.length<=MAX_EVENTS,'LEDGER');
    account(a.capital,a.buyBps,a.sellBps,a.createdAt);
    let cash=a.capital,realized=0,fees=0,last=a.createdAt,wins=0,sells=0;
    const pos=new Map(),ids=new Set(),history=[];
    for(const e of a.events){
      need(e&&typeof e.id==='string'&&/^[a-zA-Z0-9-]{8,80}$/.test(e.id)&&!ids.has(e.id),'EVENT_ID');
      need(timestamp(e.at)&&e.at>=last,'TIME');last=e.at;ids.add(e.id);
      need(symbolOk(e.symbol)&&integer(e.price,1,100000000)&&['buy','sell','mark'].includes(e.type),'INPUT');
      let p=pos.get(e.symbol);
      if(e.type==='mark'){
        need(p&&e.qty===0,'POSITION');
        p.mark=e.price;p.markAt=e.at;p.markSource='manual_mark';
        history.push({...e,fee:0,realized:null});continue;
      }
      need(integer(e.qty,1,1000000),'QUANTITY');
      const n=e.price*e.qty;
      need(integer(n,1,MAX_MONEY),'NOTIONAL');
      const fee=cost(n,e.type==='buy'?a.buyBps:a.sellBps);
      let profit=null;
      if(e.type==='buy'){
        need(cash>=n+fee,'CASH');
        p=p||{symbol:e.symbol,qty:0,basis:0};
        need(integer(p.qty+e.qty,1,1000000)&&integer(p.basis+n+fee,1,MAX_MONEY),'POSITION_LIMIT');
        cash-=n+fee;p.qty+=e.qty;p.basis+=n+fee;
      }else{
        need(p&&p.qty>=e.qty,'SHARES');
        // Exact integer weighted cost allocation; final sale clears every remaining won.
        const basis=Number(BigInt(p.basis)*BigInt(e.qty)/BigInt(p.qty));
        profit=n-fee-basis;cash+=n-fee;realized+=profit;sells++;if(profit>0)wins++;
        p.qty-=e.qty;p.basis-=basis;
      }
      fees+=fee;
      need(integer(cash,0,MAX_MONEY)&&Number.isSafeInteger(realized)&&Number.isSafeInteger(fees),'ACCOUNT_LIMIT');
      if(p.qty===0)pos.delete(e.symbol);
      else{p.mark=e.price;p.markAt=e.at;p.markSource='manual_fill';pos.set(e.symbol,p);}
      history.push({...e,fee,realized:profit});
    }
    let value=0,basis=0;
    const positions=[...pos.values()].sort((a,b)=>a.symbol.localeCompare(b.symbol)).map(p=>{
      const marketValue=p.qty*p.mark;need(integer(marketValue,1,MAX_MONEY),'VALUATION_LIMIT');
      value+=marketValue;basis+=p.basis;
      need(integer(value,0,MAX_MONEY)&&integer(basis,0,MAX_MONEY),'VALUATION_LIMIT');
      return {...p,average:p.basis/p.qty,value:marketValue,unrealized:marketValue-p.basis};
    });
    const equity=cash+value;need(integer(equity,0,MAX_MONEY),'ACCOUNT_LIMIT');
    need(equity===a.capital+realized+value-basis,'BALANCE');
    return {cash,value,basis,equity,realized,unrealized:value-basis,fees,sells,wins,positions,history,
      returnPct:(equity/a.capital-1)*100,winPct:sells?100*wins/sells:null};
  }
  function append(a,e){
    replay(a);need(a.events.length<MAX_EVENTS,'EVENT_LIMIT');
    need(!a.events.some(x=>x.id===e.id),'EVENT_ID');
    const next={...a,events:[...a.events,{id:e.id,at:e.at,type:e.type,symbol:e.symbol,qty:e.qty,price:e.price}]};
    replay(next);return next;
  }
  function load(storage){
    const raw=storage.getItem(KEY);
    if(raw===null)return null;
    need(typeof raw==='string'&&raw.length<=1000000,'LEDGER');
    const a=JSON.parse(raw);replay(a);return a;
  }
  function restore(raw){
    need(typeof raw==='string'&&raw.length<=1000000,'LEDGER');
    const parsed=JSON.parse(raw);replay(parsed);
    // Canonical allowlist: never copy arbitrary extra fields from a backup.
    const a=account(parsed.capital,parsed.buyBps,parsed.sellBps,parsed.createdAt);
    a.events=parsed.events.map(({id,at,type,symbol,qty,price})=>({id,at,type,symbol,qty,price}));
    replay(a);return a;
  }
  async function transact(storage,locks,change){
    need(locks&&typeof locks.request==='function','LOCK_UNAVAILABLE');
    return locks.request(KEY,{mode:'exclusive'},()=>{
      const old=load(storage);
      const next=change(old);replay(next);
      // Do not silently fall back to an ephemeral account or discard corrupt data.
      const raw=JSON.stringify(next);need(raw.length<=1000000,'LEDGER');
      storage.setItem(KEY,raw);
      need(storage.getItem(KEY)===raw,'STORAGE');
      return next;
    });
  }
  return {KEY,MAX_EVENTS,account,replay,append,load,restore,transact,symbolOk};
});
