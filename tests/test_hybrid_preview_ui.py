from fastapi.testclient import TestClient
import server
import nova_hybrid_archive_preview

def test_hybrid_preview_auth_manual_read_and_busy(monkeypatch):
    monkeypatch.setenv('NOVA_ACCESS_TOKEN','fixture-hybrid-only')
    monkeypatch.setattr(server,'_limit',lambda request:None)
    calls=[]
    def fake(dsn,now):
        calls.append(now)
        return dict(version='NOVA-HYBRID-ARCHIVE-PREVIEW-V1',rows=[],orders_enabled=False,selection_authorized=False)
    monkeypatch.setattr(nova_hybrid_archive_preview,'run',fake)
    with TestClient(server.app,base_url='https://testserver') as c:
        path='/api/research/hybrid-preview'
        assert c.get(path).status_code==401 and not calls
        assert c.post('/api/auth/login',json={'token':'fixture-hybrid-only','remember':True}).status_code==200
        r=c.get(path)
        assert r.status_code==200 and r.headers['cache-control']=='private, no-store' and len(calls)==1
        with server._HYBRID_PREVIEW_LOCK:
            assert c.get(path).status_code==409 and len(calls)==1
        assert c.post('/api/auth/logout').status_code==200
        assert c.get(path).status_code==401
        assert c.get(path,headers={'Authorization':'Bearer fixture-hybrid-only'}).status_code==200 and len(calls)==2

def test_hybrid_preview_is_separate_manual_workspace():
    from bs4 import BeautifulSoup
    from pathlib import Path
    s=BeautifulSoup(server.index().body.decode(),'html.parser')
    assert len(s.select('#v6FullResults #hybridPreviewLoad'))==1
    assert len(s.select('#v6FullResults #hybridPreviewResults'))==1
    assert not s.select('#recommendResults #hybridPreviewResults')
    assert s.select_one('script[src*="/static/hybrid_preview.js?"]')['src'].endswith('-hybrid1')
    sw=Path('static/sw.js').read_text()
    assert "path==='/static/hybrid_preview.js'?'-hybrid1'" in sw
    js=Path('static/hybrid_preview.js').read_text()
    assert "btn.onclick=load" in js and 'setInterval(' not in js
    assert 'selection_authorized!==false' in js and 'marketwide!==false' in js
