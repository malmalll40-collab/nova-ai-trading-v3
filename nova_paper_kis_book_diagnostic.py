"""Offline KIS KRX depth-frame diagnostics, not a trusted execution feed.

Reference: official KIS open-trading-api asking_price_krx.py (H0STASP0).
Only the documented 43-field book prefix is interpreted; unexpected field counts or
batched/encrypted frames fail closed. No socket, authentication, orders,
storage, or authorization of share/KRW units. Caller-supplied timestamps
are not proof of reception. A later independently reviewed transport and
units verification is mandatory before normalized books can be produced.
"""
import re
from datetime import datetime
from krx_publication import local,KST
from nova_paper_cloud_ledger import SYMBOL

TR="H0STASP0"
# Official current 63-field KRX layout; do not accept NXT/combined variants.
FIELD_COUNT=63
MAX_SYMBOLS=15
MAX_FRAMES=300
def result(state,**extra):
    return dict(state=state,virtual_only=True,orders_enabled=False,
        provider_calls=0,db_write=False,source_verified=False,
        session_verified=False,quantity_shares_verified=False,
        price_krw_verified=False,execution_authorized=False,**extra)

def number(v,low,high):
    if not isinstance(v,str) or not re.fullmatch(r"[0-9]{1,12}",v):
        raise ValueError("NUMBER")
    n=int(v)
    if not low<=n<=high:raise ValueError("RANGE")
    return n

def decode(frame,symbols,received,opening,now):
    """Decode only a complete, fresh, single-record KRX book frame."""
    try:
        received=local(received);opening=local(opening);now=local(now)
        if not opening<=received<=now or not 0<=(now-opening).total_seconds()<=60:
            return result("OUTSIDE_WINDOW")
        if not isinstance(symbols,(list,tuple)) or not 1<=len(symbols)<=MAX_SYMBOLS or any(not isinstance(s,str) or SYMBOL.fullmatch(s) is None for s in symbols) or len(set(symbols))!=len(symbols) or len({s[:6] for s in symbols})!=len(symbols):
            return result("SYMBOL_SCOPE_BLOCKED")
        if not isinstance(frame,str) or not 0<len(frame)<=8192:return result("FRAME_BLOCKED")
        parts=frame.split("|")
        if len(parts)!=4 or parts[:3]!=["0",TR,"001"]:return result("FRAME_SCOPE_BLOCKED")
        f=parts[3].split("^")
        if len(f)!=FIELD_COUNT:return result("FIELD_COUNT_BLOCKED")
        matched=[s for s in symbols if s[:6]==f[0]]
        if len(matched)!=1:return result("SYMBOL_BLOCKED")
        if not re.fullmatch(r"[0-9]{6}",f[1]) or f[2]!="0":
            return result("PHASE_BLOCKED")
        reference=datetime.combine(opening.date(),datetime.strptime(f[1],"%H%M%S").time(),tzinfo=KST)
        if not opening<=reference<=received or not 0<=(now-reference).total_seconds()<=2:
            return result("STALE_OR_FUTURE")
        def side(prices,qty,reverse):
            levels=[]
            empty=False
            for p,q in zip(prices,qty):
                p=number(p,0,100000000);q=number(q,0,10**9)
                if p==0 and q==0:empty=True;continue
                if p==0 or empty:raise ValueError("LEVEL_GAP")
                levels.append(dict(price_native=p,quantity_native=q))
            if not levels:raise ValueError("EMPTY_SIDE")
            ps=[x["price_native"] for x in levels]
            if ps!=sorted(set(ps),reverse=reverse):raise ValueError("ORDER")
            return levels
        asks=side(f[3:13],f[23:33],False)
        bids=side(f[13:23],f[33:43],True)
        if bids[0]["price_native"]>=asks[0]["price_native"]:return result("CROSSED_BOOK")
        if not any(x["quantity_native"] for x in bids+asks):return result("EMPTY_BOOK")
        return result("KIS_NATIVE_BOOK_DIAGNOSTIC",symbol=matched[0],reported_tr=TR,
            received_at=received.isoformat(),reference_time=reference.isoformat(),
            bids=bids,asks=asks,symbol_field_matched=True,krx_tr_matched=True)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return result("INVALID_BOOK")

def cohort(symbols,frames,opening,now):
    """Bounded offline coverage audit; never promotes native books to execution."""
    if not isinstance(symbols,(list,tuple)) or not 1<=len(symbols)<=MAX_SYMBOLS or any(not isinstance(s,str) or SYMBOL.fullmatch(s) is None for s in symbols) or len(set(symbols))!=len(symbols) or len({s[:6] for s in symbols})!=len(symbols):
        return result("SYMBOL_SCOPE_BLOCKED")
    if not isinstance(frames,list) or len(frames)>MAX_FRAMES:
        return result("FRAME_CAP_BLOCKED")
    latest={};rejected=0
    for item in frames:
        if not isinstance(item,(tuple,list)) or len(item)!=2:
            rejected+=1;continue
        q=decode(item[0],symbols,item[1],opening,now)
        if q["state"]!="KIS_NATIVE_BOOK_DIAGNOSTIC":
            rejected+=1;continue
        symbol=q["symbol"];old=latest.get(symbol)
        if old is not None and q["reference_time"]<=old["reference_time"]:
            rejected+=1;continue
        latest[symbol]=q
    missing=sorted(set(symbols)-set(latest))
    return result("NATIVE_COHORT_COMPLETE_UNVERIFIED" if not missing else "NATIVE_COHORT_INCOMPLETE",
        requested_count=len(symbols),matched_count=len(latest),missing_symbols=missing,
        rejected_frames=rejected,book_count=len(latest),all_books_verified=False)
