"""Disabled-by-default, single-owner manual virtual account API.

Existing NOVA login alone is NOT paper ownership. A separate paper secret and
server-fixed UUID are mandatory. No client-selected account, provider or DSN.
Never returns credentials; no actual broker or scheduler calls.
"""
from collections import deque
import hmac
import os
import threading
import time
from typing import Literal
from fastapi import APIRouter,HTTPException,Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel,ConfigDict,Field
from nova_paper_cloud_ledger import identity
import nova_paper_cloud_store as store

class Create(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    capital:int=Field(ge=100000,le=10**12)
    buy_bps:int=Field(ge=0,le=100)
    sell_bps:int=Field(ge=0,le=100)

class Append(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    expected_version:int=Field(ge=0,le=2000)
    event_id:str=Field(min_length=36,max_length=36)
    kind:Literal["buy","sell","mark"]
    symbol:str=Field(pattern=r"^[0-9]{6}\.K[SQ]$")
    qty:int=Field(ge=0,le=1000000)
    price:int=Field(ge=1,le=100000000)

def equal(a,b):
    return hmac.compare_digest(a.encode("utf-8"),b.encode("utf-8"))

def configured():
    if os.getenv("NOVA_PAPER_CLOUD_ENABLED")!="1":raise HTTPException(503,"PAPER_DISABLED")
    token=os.getenv("NOVA_PAPER_OWNER_TOKEN","")
    access=os.getenv("NOVA_ACCESS_TOKEN","")
    aid=os.getenv("NOVA_PAPER_OWNER_ACCOUNT_ID","")
    dsn=os.getenv("NOVA_PAPER_CLOUD_DSN","")
    # Reject absent, reused or malformed credentials; do not fall back to
    # DATABASE_URL or let shared-token/public users obtain private records.
    if not 32<=len(token)<=256 or len(access)<16 or equal(token,access) or not dsn:
        raise HTTPException(503,"PAPER_NOT_CONFIGURED")
    try:
        identity(aid)
        from psycopg.conninfo import conninfo_to_dict
        opts=conninfo_to_dict(dsn)
        if opts.get("dbname")!="nova_paper" or opts.get("user")!="nova_paper_writer" or opts.get("sslmode") not in ("require","verify-ca","verify-full"):raise ValueError()
    except Exception:raise HTTPException(503,"PAPER_NOT_CONFIGURED") from None
    return token,aid,dsn

def router(authorize):
    r=APIRouter(prefix="/api/paper-cloud")
    gate=threading.Lock();attempts=deque();slots=threading.BoundedSemaphore(2)
    def admit(request):
        token,aid,dsn=configured()
        authorize(request)
        provided=request.headers.get("X-Nova-Paper-Token","")
        if not provided or len(provided)>256 or not equal(provided,token):raise HTTPException(401,"PAPER_OWNER_REQUIRED")
        with gate:
            now=time.monotonic()
            while attempts and now-attempts[0]>=60:attempts.popleft()
            if len(attempts)>=24:raise HTTPException(429,"PAPER_RATE_LIMIT",headers={"Retry-After":"60"})
            attempts.append(now)
        return aid,dsn
    def run(request,fn):
        aid,dsn=admit(request)
        if not slots.acquire(blocking=False):raise HTTPException(429,"PAPER_BUSY",headers={"Retry-After":"2"})
        try:
            result=fn(dsn,aid)
            return JSONResponse(result,headers={"Cache-Control":"no-store","Pragma":"no-cache"})
        except ValueError as exc:
            code=str(exc)
            if code=="NO_ACCOUNT":raise HTTPException(404,code) from None
            if code in {"ACCOUNT_EXISTS","VERSION_CONFLICT","IDEMPOTENCY_CONFLICT"}:raise HTTPException(409,code) from None
            if code in {"ID","KIND","SYMBOL","PRICE","QTY","CASH","SHARES","POSITION","CAPITAL","COST","NOTIONAL","POSITION_LIMIT","ACCOUNT_LIMIT","EVENT_LIMIT"}:raise HTTPException(422,code) from None
            raise HTTPException(503,"PAPER_STORAGE_UNAVAILABLE") from None
        except Exception:raise HTTPException(503,"PAPER_STORAGE_UNAVAILABLE") from None
        finally:slots.release()
    @r.get("/account")
    def get_account(request:Request):
        return run(request,store.detail)
    @r.get("/scorecard")
    def get_scorecard(request:Request):
        from nova_paper_scorecard_sync import fetch
        return run(request,lambda d,a:fetch())
    @r.get("/evolution/{kind}")
    def get_evolution(request:Request,kind:Literal["feedback","registry","exit","risk"]):
        from nova_paper_evolution_sync import fetch
        return run(request,lambda d,a:fetch(kind))
    @r.post("/account")
    def create_account(request:Request,body:Create):
        return run(request,lambda d,a:store.create(d,a,"manual",body.capital,body.buy_bps,body.sell_bps))
    @r.post("/event")
    def add_event(request:Request,body:Append):
        return run(request,lambda d,a:store.append(d,a,body.expected_version,body.event_id,body.kind,body.symbol,body.qty,body.price))
    return r
