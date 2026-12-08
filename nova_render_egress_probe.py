"""Date-limited, private-log-only public IPv4 observation; never calls Kiwoom."""
import ipaddress
import os
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

RANGES=tuple(ipaddress.IPv4Network(x) for x in ("74.220.52.0/24","74.220.60.0/24"))
URL="https://api.ipify.org"
LOCK=threading.Lock()
_started=False

def classify(raw):
    if not isinstance(raw,bytes) or len(raw)>64:raise ValueError("RESPONSE_SIZE")
    addr=ipaddress.IPv4Address(raw.decode("ascii").strip())
    if not addr.is_global:raise ValueError("NONPUBLIC")
    return dict(status="OBSERVED",ipv4=str(addr),in_reported_ranges=any(addr in n for n in RANGES),
                kiwoom_route_verified=False,static_ip_verified=False,provider_calls=0,orders_enabled=False)

def observe(session):
    end=time.monotonic()+10
    with session.get(URL,headers={"Accept":"text/plain"},timeout=(3,4),allow_redirects=False,stream=True) as response:
        if response.status_code!=200:raise ValueError("HTTP_REJECTED")
        data=bytearray()
        for chunk in response.iter_content(64):
            data.extend(chunk)
            if len(data)>64 or time.monotonic()>end:raise ValueError("RESPONSE_LIMIT")
        return classify(bytes(data))

def allowed(env,now):
    return env.get("NOVA_RENDER_EGRESS_PROBE_DATE")==now.astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()

def _run():
    import requests
    from ops_diagnostics import emit
    try:
        with requests.Session() as session:
            session.trust_env=False
            result=observe(session)
            now=datetime.now(ZoneInfo("Asia/Seoul"))
            if os.getenv("NOVA_KIWOOM_REMAINING_DATE")==now.date().isoformat():
                from nova_kiwoom_remaining_pilot import run as remaining
                emit("kiwoom_remaining_pilot_v1",remaining(session,result,os.environ,now))
            elif os.getenv("NOVA_KIWOOM_UNIVERSE_DATE")==now.date().isoformat():
                from nova_kiwoom_symbol_research import run as expanded
                emit("kiwoom_symbol_research_v1",expanded(session,result,os.environ,now))
            elif os.getenv("NOVA_KIWOOM_AUTH_PROBE_DATE")==now.date().isoformat():
                from nova_kiwoom_auth_probe import run
                emit("kiwoom_auth_probe_v1",run(session,result,os.environ,datetime.now(ZoneInfo("Asia/Seoul"))))
    except Exception:
        result=dict(status="UNAVAILABLE",kiwoom_route_verified=False,provider_calls=0,orders_enabled=False)
    emit("render_egress_probe_v1",result)

def start_if_enabled():
    global _started
    if not allowed(os.environ,datetime.now(ZoneInfo("Asia/Seoul"))):return False
    with LOCK:
        if _started:return False
        _started=True
        threading.Thread(target=_run,daemon=True,name="nova-render-egress-probe").start()
    return True
