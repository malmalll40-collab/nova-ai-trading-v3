"""Bounded adaptive scan workers. CPU and memory are local estimates, not quota proof.
Batch boundaries retain deterministic aggregation and never submit the entire universe.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import os
import time
import threading

MAX_WORKERS=5
_LOCAL=threading.local()
_PACE_LOCK=threading.Lock()
_NEXT_START=0.0
# Conservative process-local pacing for scan KIS HTTP starts (including retries).
# This is not an entitlement or account-wide quota guarantee.
MIN_INTERVAL=.25

def configured_cap():
    try:return max(1,min(MAX_WORKERS,int(os.getenv('NOVA_SCAN_MAX_WORKERS','5'))))
    except (ValueError,TypeError):return 1

@contextmanager
def scan_context(checkpoint):
    previous=getattr(_LOCAL,'checkpoint',None)
    _LOCAL.checkpoint=checkpoint
    try:yield
    finally:_LOCAL.checkpoint=previous

def check_scan_cancel():
    check=getattr(_LOCAL,'checkpoint',None)
    if check is not None:check()

def before_scan_transport():
    """Only scan worker requests; do not delay unrelated quote requests."""
    global _NEXT_START
    check=getattr(_LOCAL,'checkpoint',None)
    if check is None:return
    while True:
        check()
        with _PACE_LOCK:
            now=time.monotonic()
            delay=_NEXT_START-now
            if delay<=0:
                _NEXT_START=now+MIN_INTERVAL
                return
        time.sleep(min(.05,delay))

def resource_sample():
    try:
        root=Path('/sys/fs/cgroup')
        quota,period=(root/'cpu.max').read_text().split()
        if quota=='max':return None
        stat=dict(line.split() for line in (root/'cpu.stat').read_text().splitlines())
        maximum=int((root/'memory.max').read_text().strip())
        mem=int((root/'memory.current').read_text().strip())/maximum
        return time.monotonic(),int(stat['usage_usec'])/1e6,int(quota)/int(period),mem
    except (OSError,ValueError,KeyError,ZeroDivisionError):return None

def choose_workers(current,cap,before,after,errors=0,provider_errors=0):
    if errors or provider_errors:return max(1,current-1)
    if before is None or after is None:return min(current,2,cap)
    elapsed=after[0]-before[0]
    if elapsed<=0 or after[2]<=0:return min(current,cap)
    cpu=max(0,(after[1]-before[1])/elapsed/after[2])
    if cpu>=.85 or after[3]>=.80:return max(1,current-1)
    if cpu<.50 and after[3]<.60:return min(cap,current+1)
    return min(cap,current)

def provider_errors():
    from nova_v578_kis_telemetry import KIS_LOAD
    return KIS_LOAD.snapshot()['recent_provider_errors']

def analyze_ordered(rows,analyze,checkpoint,*,cap=1,on_progress=None,metrics=None,
                    sample=resource_sample,error_count=provider_errors):
    """Parallelize fetch/analysis only; emit original order, keep ranking single-threaded.
    Cancel stops future submission; in-flight transport finishes or reaches its existing timeout.
    """
    cap=max(1,min(MAX_WORKERS,int(cap)))
    stats=metrics if metrics is not None else {}
    stats.update(max_workers=cap,peak_workers=1,batches=0,worker_changes=0)
    started=time.monotonic()
    def task(row):
        with scan_context(checkpoint):
            checkpoint()
            try:return analyze(row),None
            except Exception as exc:
                checkpoint()
                return None,exc
    if cap==1:
        for i,row in enumerate(rows):
            checkpoint()
            if on_progress:on_progress(i,1,None if not i else round((time.monotonic()-started)/i*(len(rows)-i)))
            value,error=task(row)
            checkpoint()
            yield i,row,value,error
        return
    workers=min(2,cap);offset=0
    with ThreadPoolExecutor(max_workers=cap,thread_name_prefix='nova-scan') as pool:
        while offset<len(rows):
            checkpoint()
            initial=sample()
            if initial is not None and initial[3]>=.80:workers=1
            count=min(workers,len(rows)-offset)
            stats['peak_workers']=max(stats['peak_workers'],count)
            stats['batches']+=1
            if on_progress:on_progress(offset,count,None if not offset else round((time.monotonic()-started)/offset*(len(rows)-offset)))
            before=initial;old_errors=error_count()
            batch=rows[offset:offset+count]
            futures=[pool.submit(task,row) for row in batch]
            errors=0
            try:
                for j,(row,future) in enumerate(zip(batch,futures)):
                    checkpoint()
                    value,error=future.result()
                    checkpoint()
                    errors+=int(error is not None)
                    yield offset+j,row,value,error
                    if on_progress and j+1<count:
                        done=offset+j+1
                        on_progress(done,count,round((time.monotonic()-started)/done*(len(rows)-done)))
            finally:
                for future in futures:future.cancel()
            offset+=count
            new=choose_workers(workers,cap,before,sample(),errors,max(0,error_count()-old_errors))
            stats['worker_changes']+=int(new!=workers)
            workers=new
