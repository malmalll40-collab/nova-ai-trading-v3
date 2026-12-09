import pytest
from datetime import datetime
from nova_scan_latency_profile import profile_scan,ScanTiming
import market_scanner as ms

class Clock:
    t=0.
    def __call__(self):return self.t
    def step(self,n):self.t+=n

class Client:
    def __init__(self,clock):self.clock=clock;self.calls=[]
    def candidate_dates(self,now):return ["20261125"]
    def fetch_day(self,date,market):
        self.calls.append((date,market));self.clock.step(2)
        return [{"symbol":f"{i+1:06}.KS","name":"fixture","market":market,
                 "close":10000.,"volume":100000,"turnover_krw":20000000000+i*1000000,
                 "market_cap_krw":500000000000,"change_pct":2.} for i in range(3)]

def test_real_scanner_parity_and_callback_timing():
    c=Clock();client=Client(c);seen=[]
    def analyze(s,d):
        seen.append((s,d));c.step(3);return {}
    kw=dict(market="kospi",api_key="fixture",analyze=lambda s:None,
            analyze_asof=analyze,pattern_only=True,depth=24,
            now=datetime(2026,11,26,12,tzinfo=ms.KST))
    result,t=profile_scan(client=client,clock=c,**kw)
    assert t["total_seconds"]==11
    assert t["phases"]["snapshot"]["seconds"]==2
    assert t["phases"]["symbol_analysis"]["seconds"]==9
    assert t["phases"]["symbol_analysis"]["calls"]==3
    assert t["extra_calls_added"]==0 and len(client.calls)==1
    first=seen.copy();seen.clear()
    raw=ms.run_market_scan(client=Client(c),**kw)
    assert result==raw and first==seen

def test_error_and_cancel_passthrough():
    c=Clock();s=ScanTiming(c)
    def fail():
        c.step(1);raise RuntimeError("fixture")
    with pytest.raises(RuntimeError):s.call("symbol_analysis",fail)
    assert s.report(1)["phases"]["symbol_analysis"]["errors"]==1
    def runner(client,check_cancel,**kw):check_cancel()
    def cancel():raise ms.MarketScanError("cancelled","fixture")
    with pytest.raises(ms.MarketScanError) as e:
        profile_scan(client=Client(c),clock=c,runner=runner,check_cancel=cancel)
    assert e.value.code=="cancelled"

def test_empty_and_anomaly():
    s=ScanTiming(lambda:0.)
    r=s.report(0.)
    assert r["phases"]["snapshot"]["median_seconds"] is None
    s.samples["snapshot"]=[2.]
    assert s.report(1.)["overlap_or_clock_anomaly"]
    assert not r["network_vs_cpu_separated"]
    with pytest.raises(ValueError):profile_scan(client=None)
