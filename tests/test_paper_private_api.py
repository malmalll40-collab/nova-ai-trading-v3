"""Private paper API admission; no live DB or provider calls."""
from fastapi import FastAPI,HTTPException,Request
from fastapi.testclient import TestClient
import nova_paper_private_api as p

OWNER="o"*40
ACCESS="a"*40
AID="00000000-0000-0000-0000-000000000001"
DSN="postgresql://nova_paper_writer:test_only@localhost/nova_paper?sslmode=require"
def client(monkeypatch):
    for k,v in {"NOVA_PAPER_CLOUD_ENABLED":"1","NOVA_ACCESS_TOKEN":ACCESS,"NOVA_PAPER_OWNER_TOKEN":OWNER,"NOVA_PAPER_OWNER_ACCOUNT_ID":AID,"NOVA_PAPER_CLOUD_DSN":DSN}.items():monkeypatch.setenv(k,v)
    def authorize(r:Request):
        if r.headers.get("Authorization")!="Bearer "+ACCESS:raise HTTPException(401,"AUTH")
    app=FastAPI();app.include_router(p.router(authorize));return TestClient(app)
def headers():return {"Authorization":"Bearer "+ACCESS,"X-Nova-Paper-Token":OWNER}
def forbidden(*a):raise AssertionError("storage not authorized")
def test_disabled_or_wrong_owner_never_calls_storage(monkeypatch):
    c=client(monkeypatch);monkeypatch.setattr(p.store,"detail",forbidden)
    assert c.get("/api/paper-cloud/account",headers={"Authorization":"Bearer "+ACCESS}).status_code==401
    assert c.get("/api/paper-cloud/account",headers={"X-Nova-Paper-Token":OWNER}).status_code==401
    monkeypatch.setenv("NOVA_PAPER_CLOUD_ENABLED","0")
    assert c.get("/api/paper-cloud/account",headers=headers()).status_code==503
def test_no_reused_secret_wrong_database_or_public_mode(monkeypatch):
    c=client(monkeypatch);monkeypatch.setattr(p.store,"detail",forbidden)
    for k,v in [("NOVA_PAPER_OWNER_TOKEN",ACCESS),("NOVA_ACCESS_TOKEN",""),("NOVA_PAPER_CLOUD_DSN",DSN.replace("/nova_paper?","/neondb?")),("NOVA_PAPER_CLOUD_DSN",DSN.replace("sslmode=require","sslmode=disable")),("NOVA_PAPER_OWNER_ACCOUNT_ID","bad")]:
        with monkeypatch.context() as m:
            m.setenv(k,v);assert c.get("/api/paper-cloud/account",headers=headers()).status_code==503
def test_read_and_create_fixed_server_account(monkeypatch):
    c=client(monkeypatch);calls=[]
    def detail(d,a):calls.append((d,a));return {"virtual_only":True,"orders_enabled":False}
    def create(d,a,s,capital,buy,sell):calls.append((d,a,s,capital,buy,sell));return {"virtual_only":True}
    monkeypatch.setattr(p.store,"detail",detail);monkeypatch.setattr(p.store,"create",create)
    r=c.get("/api/paper-cloud/account",headers=headers());assert r.status_code==200 and r.headers["Cache-Control"]=="no-store"
    body={"capital":10000000,"buy_bps":15,"sell_bps":15}
    assert c.post("/api/paper-cloud/account",headers=headers(),json=body).status_code==200
    assert c.post("/api/paper-cloud/account",headers=headers(),json=dict(body,account_id=AID)).status_code==422
    assert calls==[(DSN,AID),(DSN,AID,"manual",10000000,15,15)]
def test_event_idempotency_conflict_and_sanitized_failure(monkeypatch):
    c=client(monkeypatch);calls=[]
    body={"expected_version":0,"event_id":"00000000-0000-0000-0000-000000000002","kind":"buy","symbol":"005930.KS","qty":1,"price":100}
    def append(*args):calls.append(args);raise ValueError("VERSION_CONFLICT")
    monkeypatch.setattr(p.store,"append",append)
    assert c.post("/api/paper-cloud/event",headers=headers(),json=body).status_code==409
    assert calls[0][:2]==(DSN,AID)
    assert c.post("/api/paper-cloud/event",headers=headers(),json=dict(body,price=True)).status_code==422
    assert c.post("/api/paper-cloud/event",headers=headers(),json=dict(body,kind="order")).status_code==422
    def fail(*a):raise RuntimeError("PRIVATE_DSN_SENTINEL")
    monkeypatch.setattr(p.store,"append",fail)
    r=c.post("/api/paper-cloud/event",headers=headers(),json=body)
    assert r.status_code==503 and "PRIVATE_DSN_SENTINEL" not in r.text
def test_bounded_owner_reads_and_empty_account(monkeypatch):
    c=client(monkeypatch)
    def missing(*a):raise ValueError("NO_ACCOUNT")
    monkeypatch.setattr(p.store,"detail",missing)
    assert c.get("/api/paper-cloud/account",headers=headers()).status_code==404
    for _ in range(23):assert c.get("/api/paper-cloud/account",headers=headers()).status_code==404
    assert c.get("/api/paper-cloud/account",headers=headers()).status_code==429


def test_scorecard_requires_dual_owner_auth_and_no_store(monkeypatch):
    import nova_paper_scorecard_sync as s
    c=client(monkeypatch)
    calls=[]
    def fetch():
        calls.append(True)
        return s.result("NO_RESEARCH_ARTIFACT")
    monkeypatch.setattr(s,"fetch",fetch)
    assert c.get("/api/paper-cloud/scorecard",headers={"Authorization":"Bearer "+ACCESS}).status_code==401
    assert not calls
    got=c.get("/api/paper-cloud/scorecard",headers=headers())
    assert got.status_code==200 and got.headers["Cache-Control"]=="no-store"
    assert got.json()["state"]=="NO_RESEARCH_ARTIFACT" and calls==[True]
