"""Isolated virtual KRW ledger. No provider, broker, scheduler or production API."""
from datetime import datetime,timezone
import re
from uuid import UUID

MAX_MONEY=10**12
MAX_EVENTS=2000
SYMBOL=re.compile(r"[0-9]{6}\.K[SQ]")
STRATEGY=re.compile(r"[a-z][a-z0-9_-]{0,39}")

def require(ok,code):
    if not ok:raise ValueError(code)

def integer(x,lo,hi):
    return type(x) is int and lo<=x<=hi

def identity(x):
    require(isinstance(x,str),"ID")
    try:ok=str(UUID(x))==x
    except (ValueError,AttributeError):ok=False
    require(ok,"ID")
    return x

def stamp(x):
    require(isinstance(x,str),"TIME")
    try:d=datetime.fromisoformat(x)
    except ValueError:raise ValueError("TIME") from None
    require(d.tzinfo is not None,"TIME")
    return d.astimezone(timezone.utc)

def fee(n,bps):
    return (n*bps+9999)//10000

def account(account_id,strategy,capital,buy_bps,sell_bps,created_at):
    identity(account_id)
    require(isinstance(strategy,str) and STRATEGY.fullmatch(strategy),"STRATEGY")
    require(integer(capital,100000,MAX_MONEY),"CAPITAL")
    require(integer(buy_bps,0,100) and integer(sell_bps,0,100),"COST")
    stamp(created_at)
    return dict(account_id=account_id,strategy=strategy,capital=capital,buy_bps=buy_bps,sell_bps=sell_bps,created_at=created_at)

def event(event_id,kind,symbol,qty,price,at):
    identity(event_id)
    require(kind in ("buy","sell","mark"),"KIND")
    require(isinstance(symbol,str) and SYMBOL.fullmatch(symbol),"SYMBOL")
    require(integer(price,1,100000000),"PRICE")
    require(integer(qty,0,0) if kind=="mark" else integer(qty,1,1000000),"QTY")
    stamp(at)
    return dict(event_id=event_id,kind=kind,symbol=symbol,qty=qty,price=price,at=at)

def replay(a,events):
    require(isinstance(a,dict) and account(**a)==a,"ACCOUNT")
    require(isinstance(events,list) and len(events)<=MAX_EVENTS,"EVENT_LIMIT")
    cash=a["capital"];last=stamp(a["created_at"]);pos={};seen=set()
    realized=fees=wins=sells=0
    for e in events:
        require(isinstance(e,dict) and event(**e)==e,"EVENT")
        require(e["event_id"] not in seen,"DUPLICATE")
        seen.add(e["event_id"]);when=stamp(e["at"]);require(when>=last,"TIME");last=when
        sym=e["symbol"];q=e["qty"];price=e["price"];kind=e["kind"]
        p=pos.get(sym)
        if kind=="mark":
            require(p is not None,"POSITION")
            p.update(mark=price,mark_at=e["at"]);continue
        n=q*price;require(integer(n,1,MAX_MONEY),"NOTIONAL")
        c=fee(n,a["buy_bps"] if kind=="buy" else a["sell_bps"]);fees+=c
        if kind=="buy":
            require(cash>=n+c,"CASH")
            p=p or dict(qty=0,basis=0)
            p["qty"]+=q;p["basis"]+=n+c;cash-=n+c
            require(integer(p["qty"],1,1000000) and integer(p["basis"],1,MAX_MONEY),"POSITION_LIMIT")
        else:
            require(p is not None and p["qty"]>=q,"SHARES")
            basis=p["basis"]*q//p["qty"];profit=n-c-basis
            realized+=profit;wins+=profit>0;sells+=1;cash+=n-c
            p["qty"]-=q;p["basis"]-=basis
        if p["qty"]:
            p.update(mark=price,mark_at=e["at"]);pos[sym]=p
        else:del pos[sym]
        require(integer(cash,0,MAX_MONEY),"ACCOUNT_LIMIT")
    value=sum(p["qty"]*p["mark"] for p in pos.values())
    basis=sum(p["basis"] for p in pos.values());equity=cash+value
    require(integer(equity,0,MAX_MONEY) and equity==a["capital"]+realized+value-basis,"BALANCE")
    return dict(account_id=a["account_id"],strategy=a["strategy"],version=len(events),cash=cash,positions=pos,
        equity=equity,realized=realized,unrealized=value-basis,fees=fees,wins=wins,sells=sells,
        return_pct=100*(equity/a["capital"]-1),orders_enabled=False,virtual_only=True)
