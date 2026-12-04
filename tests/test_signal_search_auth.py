"""Verify real server authentication, without database or provider access."""
from fastapi.testclient import TestClient
import server
import nova_signal_search

def test_selected_search_uses_server_cookie_or_bearer(monkeypatch):
    monkeypatch.setenv("NOVA_ACCESS_TOKEN","fixture-only-selected-search")
    monkeypatch.setattr(server,"_limit",lambda request:None)
    calls=[]
    def fake(dsn,*args):
        calls.append(args)
        return {"status":"READY","rows":[],"research_only":True}
    monkeypatch.setattr(nova_signal_search,"search",fake)
    with TestClient(server.app,base_url="https://testserver") as c:
        path="/api/research/signal-search"
        assert c.get(path).status_code==401 and not calls
        login=c.post("/api/auth/login",json={"token":"fixture-only-selected-search","remember":True})
        assert login.status_code==200 and "httponly" in login.headers["set-cookie"].lower()
        assert c.get(path).status_code==200 and len(calls)==1
        assert c.post("/api/auth/logout").status_code==200
        assert c.get(path).status_code==401 and len(calls)==1
        assert c.get(path,headers={"Authorization":"Bearer fixture-only-selected-search"}).status_code==200 and len(calls)==2
