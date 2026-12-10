"""One bounded KIS HTTPS book observation through existing research admission.

Reference: official KIS open-trading-api backtester get_quote, FHKST01010200.
No token creation, new account, retry, socket, persistence or execution.
A quote snapshot does not establish response identity, continuous monitoring,
exchange/session time, or verified share/KRW units.
"""
import json,re
from datetime import datetime
import requests
from krx_publication import local,KST
from krx_calendar_verified import get_krx_calendar
from nova_v578_kis_telemetry import KIS_LOAD
from nova_paper_cloud_ledger import require
from nova_paper_kis_book_diagnostic import number

HOST="https://openapi.koreainvestment.com:9443"
PATH="/uapi/domestic-stock/v1/quotations/inquire-asking-price-exp-ccn"
TR="FHKST01010200"
MAX_BYTES=65536
def result(state,**extra):
    return dict(state=state,virtual_only=True,orders_enabled=False,db_write=False,
        execution_authorized=False,source_verified=False,session_verified=False,
        quantity_shares_verified=False,price_krw_verified=False,continuous_monitoring_verified=False,**extra)

def decode(payload,code):
    if not isinstance(payload,dict) or payload.get("rt_cd")!="0":
        return result("PROVIDER_REJECTED")
    o=payload.get("output1")
    if not isinstance(o,dict):return result("BOOK_MISSING")
    try:
        sides={}
        for side,prefix,reverse in (("bids","bidp",True),("asks","askp",False)):
            levels=[];empty=False
            for i in range(1,11):
                p=number(o[prefix+str(i)],0,100000000)
                q=number(o[prefix+"_rsqn"+str(i)],0,10**9)
                if not p and not q:empty=True;continue
                require(p>0 and not empty,"LEVEL_GAP")
                levels.append(dict(price_native=p,quantity_native=q))
            require(bool(levels),"EMPTY")
            prices=[x["price_native"] for x in levels]
            require(prices==sorted(set(prices),reverse=reverse),"ORDER")
            sides[side]=levels
        require(sides["bids"][0]["price_native"]<sides["asks"][0]["price_native"],"CROSSED")
        require(any(x["quantity_native"] for v in sides.values() for x in v),"EMPTY")
        return result("KIS_HTTPS_NATIVE_BOOK_UNVERIFIED",requested_code=code,
            reported_symbol_field_present=any(k in o for k in ("mksc_shrn_iscd","stck_shrn_iscd","stck_iscd")),
            reported_time_field_present=any(k in o for k in ("aspr_acpt_hour","bsop_hour","stck_cntg_hour")),
            bid_levels=len(sides["bids"]),ask_levels=len(sides["asks"]),**sides)
    except (ValueError,TypeError,KeyError):return result("BOOK_LAYOUT_BLOCKED")

def observe(client,proof,code,*,enabled=False,clock=None,telemetry=KIS_LOAD,session_factory=requests.Session):
    """Internal only: an existing authenticated KIS object, with admitted proof.
    Restrict to one fixed symbol and explicit authorized regular session.
    The caller may not use this to bypass foreground or shared quota guards.
    """
    if enabled is not True:return result("DISABLED",provider_calls=0)
    if code!="005930":return result("SYMBOL_SCOPE_BLOCKED",provider_calls=0)
    clock=clock or (lambda:datetime.now(KST))
    def in_session():
        now=local(clock());cal=get_krx_calendar(now.date());d=now.date().isoformat()
        return cal.is_session(d) and local(cal.session_open(d).to_pydatetime())<=now<local(cal.session_close(d).to_pydatetime())
    calls=0
    try:
        if not in_session():return result("OUTSIDE_SESSION",provider_calls=0)
        if not telemetry.shared_gate_installed():return result("SHARED_QUOTA_GATE_MISSING",provider_calls=0)
        fields=[getattr(client,k,None) for k in ("key","secret","token")]
        if not all(isinstance(x,str) and 0<len(x)<=8192 and not any(c.isspace() for c in x) for x in fields):
            return result("EXISTING_TOKEN_REQUIRED",provider_calls=0)
        key,secret,token=fields
        with session_factory() as session:
            session.trust_env=False
            with telemetry.research_attempt(proof,pre_dispatch=in_session):
                calls=1
                started=local(clock())
                with session.get(HOST+PATH,headers={"authorization":"Bearer "+token,"appkey":key,
                    "appsecret":secret,"tr_id":TR,"custtype":"P","accept":"application/json"},
                    params={"FID_COND_MRKT_DIV_CODE":"J","FID_INPUT_ISCD":code},
                    timeout=(3,3),allow_redirects=False,stream=True) as resp:
                    status=resp.status_code
                    if status!=200:
                        telemetry.failure()
                        return result("HTTP_REJECTED",provider_calls=calls,http_status=status if type(status) is int and 100<=status<=599 else 0)
                    data=bytearray()
                    for chunk in resp.iter_content(8192):
                        data.extend(chunk)
                        if len(data)>MAX_BYTES or (local(clock())-started).total_seconds()>5:
                            telemetry.failure()
                            return result("RESPONSE_BOUND_BLOCKED",provider_calls=calls)
                end=local(clock())
                if not in_session() or not 0<=(end-started).total_seconds()<=5:
                    return result("RECEIPT_CLOCK_BLOCKED",provider_calls=calls)
                q=decode(json.loads(data),code)
                return dict(q,provider_calls=calls,received_at=end.isoformat(),
                    request_elapsed_ms=round((end-started).total_seconds()*1000))
    except Exception:
        return result("OBSERVATION_BLOCKED_OR_FAILED",provider_calls=calls)
