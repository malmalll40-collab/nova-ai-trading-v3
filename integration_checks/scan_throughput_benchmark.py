"""Controlled timing comparison, no broker requests, no production credentials.
The old code comes from the PR base parent. Latencies are synthetic and scaled.
Never treat output as live search timing or quota proof.
"""
import json
import subprocess
import time
import types
from statistics import median
import adaptive_scan as new

def old_module():
    module=types.ModuleType('old_adaptive_scan')
    source=subprocess.check_output(['git','show','HEAD^1:adaptive_scan.py'],text=True)
    exec(compile(source,'old_adaptive_scan.py','exec'),module.__dict__)
    return module

def measure(module,cap,latency,cpu_fraction,baseline=False):
    module._NEXT_START=0.
    # Time-compressed deterministic workload: each symbol has four KIS
    # HTTP calls, a serial compute phase, and independent financial waiting.
    if baseline:module.MIN_INTERVAL=0.
    elif module is new:
        module.MIN_INTERVAL=.010;module.ERROR_INTERVAL=.050
    else:module.MIN_INTERVAL=.025
    ticks=[0]
    def sample():
        ticks[0]+=1;t=float(ticks[0])
        return t,t*.15*cpu_fraction,.15,.42
    def work(row):
        for _ in range(4):
            if module is new:
                with module.scan_transport():time.sleep(latency)
            else:
                module.before_scan_transport();time.sleep(latency)
            time.sleep(.010)
        if module is new:
            with module.scan_compute():time.sleep(.020)
        else:time.sleep(.020)
        time.sleep(.030 if row%4 else .080)
        return row
    stats={};rows=list(range(12))
    start=time.monotonic()
    result=list(module.analyze_ordered(rows,work,lambda:None,cap=cap,metrics=stats,
                sample=sample,error_count=lambda:0))
    elapsed=time.monotonic()-start
    assert [value for _,_,value,error in result if error is None]==rows
    return elapsed,stats['peak_workers']

def main():
    old=old_module()
    results=[]
    for name,latency,cpu in [('fast_io',.005,.30),('slow_io',.040,.30),('cpu_pressure_reading',.005,.90)]:
        row={'scenario':name,'simulated':True,'symbols':12,'provider_calls_per_symbol':4}
        for label,module,cap,base in [('old_serial',old,1,True),('old_adaptive5',old,5,False),
                                      ('new_serial',new,1,False),('new_rolling2',new,2,False)]:
            samples=[measure(module,cap,latency,cpu,base) for _ in range(2)]
            row[label]={'seconds':round(median(t for t,_ in samples),3),
                        'peak_scheduled':max(p for _,p in samples)}
        results.append(row)
    print('NOVA_OFFLINE_BENCHMARK '+json.dumps(results,sort_keys=True))
if __name__=='__main__':main()
