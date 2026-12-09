"""Opt-in scan latency diagnostic. No automatic invocation, extra requests,
retries, provider parallelism, persistence or recommendation policy changes.
Caller supplies the existing client and analysis callbacks.
"""
from collections import defaultdict
from math import isfinite
from time import perf_counter

PHASES=("snapshot","symbol_analysis","auxiliary","progress","cancellation_check")

class ScanTiming:
    def __init__(self,clock=perf_counter):
        self.clock=clock
        self.samples=defaultdict(list)
        self.errors=defaultdict(int)
    def call(self,phase,fn,*args,**kwargs):
        if phase not in PHASES:raise ValueError("PHASE")
        start=self.clock()
        try:
            return fn(*args,**kwargs)
        except BaseException:
            self.errors[phase]+=1
            raise
        finally:
            elapsed=self.clock()-start
            if isfinite(elapsed) and elapsed>=0:self.samples[phase].append(elapsed)
    def report(self,total):
        if not isfinite(total) or total<0:raise ValueError("CLOCK")
        def stats(phase):
            times=sorted(self.samples[phase]);n=len(times)
            return dict(calls=n,errors=self.errors[phase],seconds=round(sum(times),6),
                        median_seconds=round((times[(n-1)//2]+times[n//2])/2,6) if n else None,
                        max_seconds=round(times[-1],6) if n else None)
        phases={p:stats(p) for p in PHASES}
        measured=sum(sum(self.samples[p]) for p in PHASES)
        # No nested callback timing expected; do not infer negative residual.
        residual=total-measured
        return dict(total_seconds=round(total,6),phases=phases,
            unclassified_seconds=round(max(0,residual),6),
            overlap_or_clock_anomaly=residual<-1e-6,
            network_vs_cpu_separated=False,provider_request_count_verified=False,
            extra_calls_added=0,production_changed=False)

class TimedClient:
    def __init__(self,client,timing):
        self._client=client;self._timing=timing
    def __getattr__(self,key):
        return getattr(self._client,key)
    def fetch_day(self,*args,**kwargs):
        return self._timing.call("snapshot",self._client.fetch_day,*args,**kwargs)

def profile_scan(*,client,clock=perf_counter,runner=None,**kwargs):
    """Explicit wrapper around the original scanner. Return original result
    untouched plus timing separately. Failure/cancellation propagates unchanged.
    No new client creation, no replay, no credential or symbol output.
    """
    if client is None:raise ValueError("EXPLICIT_CLIENT")
    if runner is None:
        from market_scanner import run_market_scan
        runner=run_market_scan
    timer=ScanTiming(clock)
    original=dict(kwargs)
    for key,phase in (("analyze","symbol_analysis"),("analyze_asof","symbol_analysis"),
                      ("auxiliary_flow","auxiliary"),("progress","progress"),("check_cancel","cancellation_check")):
        fn=original.get(key)
        if fn is not None:
            original[key]=lambda *a,_fn=fn,_phase=phase,**kw:timer.call(_phase,_fn,*a,**kw)
    start=clock()
    result=runner(client=TimedClient(client,timer),**original)
    return result,timer.report(clock()-start)
