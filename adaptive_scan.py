"""Bounded rolling scan scheduler, separate KIS transport and CPU phases.
Local pacing protects scan traffic; it is not evidence of account-wide quota.
"""
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from contextlib import contextmanager
from pathlib import Path
import os
import time
import threading

MAX_WORKERS=5
_LOCAL=threading.local()
_KIS_LOCK=threading.Lock()
_CPU_LOCK=threading.Lock()
_NEXT_START=0.0
MIN_INTERVAL=.10
ERROR_INTERVAL=.50

def configured_cap():
    try:return max(1,min(MAX_WORKERS,int(os.getenv('NOVA_SCAN_MAX_WORKERS','2'))))
    except (ValueError,TypeError):return 1

@contextmanager
def scan_context(checkpoint,metrics=None):
    previous=getattr(_LOCAL,'checkpoint',None)
    old_metrics=getattr(_LOCAL,'metrics',None)
    _LOCAL.checkpoint=checkpoint
    _LOCAL.metrics=metrics
    try:yield
    finally:_LOCAL.checkpoint=previous;_LOCAL.metrics=old_metrics

def check_scan_cancel():
    check=getattr(_LOCAL,'checkpoint',None)
    if check is not None:check()

def _add(key,value):
    stats=getattr(_LOCAL,'metrics',None)
    if stats is not None:stats[key]=stats.get(key,0)+value

@contextmanager
def _interruptible_lock(lock):
    while not lock.acquire(timeout=.05):check_scan_cancel()
    try:
        check_scan_cancel()
        yield
    finally:lock.release()

@contextmanager
def scan_transport(recent_errors=lambda:0):
    """Serialize physical scan KIS calls, not DART or CPU work.
    At least the original sequential success delay follows each HTTP attempt.
    Do not accelerate beyond the old serial transport without quota proof.
    """
    global _NEXT_START
    if getattr(_LOCAL,'checkpoint',None) is None:
        yield
        return
    entered=time.monotonic()
    with _interruptible_lock(_KIS_LOCK):
        while True:
            check_scan_cancel()
            delay=_NEXT_START-time.monotonic()
            if delay<=0:break
            time.sleep(min(.05,delay))
        started=time.monotonic()
        _add('kis_wait_seconds',started-entered)
        _add('kis_calls',1)
        try:yield
        finally:
            finished=time.monotonic()
            _add('kis_transport_seconds',finished-started)
            _NEXT_START=finished+(ERROR_INTERVAL if recent_errors() else MIN_INTERVAL)

@contextmanager
def scan_compute():
    """Keep CPU-heavy indicator calculations from competing across scan threads."""
    if getattr(_LOCAL,'checkpoint',None) is None:
        yield
        return
    entered=time.monotonic()
    with _interruptible_lock(_CPU_LOCK):
        start=time.monotonic()
        _add('compute_wait_seconds',start-entered)
        try:yield
        finally:_add('compute_seconds',time.monotonic()-start)

@contextmanager
def scan_phase(name):
    started=time.monotonic()
    try:yield
    finally:_add(name+'_seconds',time.monotonic()-started)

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
    """Refill a freed slot immediately; buffer at most 2*cap positions.
    Only coordinator emits original candidate order; preserve ranking and cancellation.
    """
    cap=max(1,min(MAX_WORKERS,int(cap)))
    stats=metrics if metrics is not None else {}
    stats.update(max_workers=cap,peak_workers=0,batches=0,worker_changes=0,completed=0,
                 kis_calls=0,kis_wait_seconds=0.,kis_transport_seconds=0.,
                 compute_wait_seconds=0.,compute_seconds=0.,financial_seconds=0.,
                 input_seconds=0.,task_seconds=0.)
    started=time.monotonic()
    def task(row):
        local={}
        with scan_context(checkpoint,local):
            checkpoint()
            start=time.monotonic()
            try:value,error=analyze(row),None
            except Exception as exc:
                checkpoint()
                value,error=None,exc
            local['task_seconds']=time.monotonic()-start
            return value,error,local
    def collect(local):
        for key,value in local.items():stats[key]=stats.get(key,0)+value
        stats['completed']+=1
    def report(done,workers):
        if on_progress:on_progress(done,workers,None if not done else round((time.monotonic()-started)/done*(len(rows)-done)))
    def finish():
        stats['deep_elapsed_seconds']=round(time.monotonic()-started,3)
        for key in tuple(stats):
            if key.endswith('_seconds'):stats[key]=round(stats[key],3)
    if cap==1:
        try:
            for i,row in enumerate(rows):
                checkpoint();report(i,1)
                stats['peak_workers']=1
                value,error,local=task(row)
                checkpoint();collect(local)
                yield i,row,value,error
        finally:finish()
        return
    workers=min(2,cap);submit=emit=0;pending={};buffer={}
    before=sample();old_errors=error_count()
    if before is not None and before[3]>=.80:workers=1
    if old_errors:workers=1
    with ThreadPoolExecutor(max_workers=cap,thread_name_prefix='nova-scan') as pool:
        def refill():
            nonlocal submit
            while len(pending)<workers and submit<len(rows) and submit-emit<2*cap:
                checkpoint()
                future=pool.submit(task,rows[submit])
                pending[future]=submit
                submit+=1
                stats['peak_workers']=max(stats['peak_workers'],len(pending))
            report(stats['completed'],len(pending))
        try:
            refill()
            while pending or buffer:
                checkpoint()
                if pending:
                    done,_=wait(tuple(pending),timeout=.10,return_when=FIRST_COMPLETED)
                    if not done:continue
                    errors=0
                    for future in sorted(done,key=lambda f:pending[f]):
                        index=pending.pop(future)
                        value,error,local=future.result()
                        checkpoint()
                        collect(local);errors+=int(error is not None)
                        buffer[index]=(value,error)
                    stats['batches']+=1
                    after=sample();new_errors=error_count()
                    new=choose_workers(workers,cap,before,after,errors,max(0,new_errors-old_errors))
                    if new_errors:new=1
                    stats['worker_changes']+=int(new!=workers)
                    workers=new;before=after;old_errors=new_errors
                    refill()
                while emit in buffer:
                    checkpoint()
                    index=emit;value,error=buffer.pop(index);emit+=1
                    yield index,rows[index],value,error
                refill()
        finally:
            for future in pending:future.cancel()
            finish()
