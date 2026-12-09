"""Pure snapshot-only virtual book consumption, not actual fill evidence.

Input is normalized, independently verified KRX share quantity and KRW price.
Existing Kiwoom ka10004 snapshot explicitly lacks these verifications and must
remain blocked. No provider request, queue priority, execution or order API.
"""
from nova_paper_cloud_ledger import require,integer,stamp,fee,SYMBOL
from zoneinfo import ZoneInfo
KST=ZoneInfo("Asia/Seoul")
def simulate(*,symbol,side,quantity,limit,created_at,now,book,bps=30):
    require(isinstance(symbol,str) and SYMBOL.fullmatch(symbol),"SYMBOL")
    require(side in ("buy","sell") and integer(quantity,1,1000000),"ORDER")
    require(limit is None or integer(limit,1,100000000),"LIMIT")
    require(integer(bps,0,100),"COST")
    start=stamp(created_at);end=stamp(now)
    base=dict(virtual_only=True,orders_enabled=False,provider_calls=0,actual_fill_verified=False,
              queue_priority_verified=False,liquidity_persistence_verified=False,filled=0,unfilled=quantity,fee=0,notional=0,levels=[])
    if not isinstance(book,dict) or any(book.get(k) is not True for k in ("symbol_verified","exchange_verified","session_verified","quantity_shares_verified","price_krw_verified","source_verified")):
        return dict(base,state="UNVERIFIED_BOOK")
    if book.get("symbol")!=symbol or book.get("exchange")!="KRX":return dict(base,state="SCOPE_MISMATCH")
    try:
        observed=stamp(book["observed_at"]);reference=stamp(book["reference_time"])
        if not start<=reference<=observed<=end or (end-reference).total_seconds()>2 or start.astimezone(KST).date()!=end.astimezone(KST).date():return dict(base,state="STALE_OR_PREORDER_BOOK")
        sides={}
        for key in ("bids","asks"):
            levels=book[key]
            require(isinstance(levels,list) and 1<=len(levels)<=10,"DEPTH")
            require(all(isinstance(v,dict) and set(v)=={"price","shares"} and integer(v["price"],1,100000000) and integer(v["shares"],0,10**9) for v in levels),"DEPTH")
            prices=[v["price"] for v in levels]
            require(prices==sorted(set(prices),reverse=key=="bids"),"DEPTH_ORDER");sides[key]=levels
        require(sides["bids"][0]["price"]<sides["asks"][0]["price"],"CROSSED_BOOK")
    except (ValueError,TypeError,KeyError):return dict(base,state="INVALID_BOOK")
    remaining=quantity;fills=[];total=0
    for v in sides["asks" if side=="buy" else "bids"]:
        px=v["price"]
        if limit is not None and (px>limit if side=="buy" else px<limit):break
        take=min(remaining,v["shares"])
        if take:
            total+=take*px
            if total>10**12:return dict(base,state="NOTIONAL_LIMIT")
            fills.append(dict(price=px,shares=take));remaining-=take
        if not remaining:break
    return dict(base,state="SNAPSHOT_FULL" if remaining==0 else "SNAPSHOT_PARTIAL" if fills else "SNAPSHOT_NO_FILL",
                filled=quantity-remaining,unfilled=remaining,fee=fee(total,bps),notional=total,levels=fills)
