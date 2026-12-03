from datetime import date,datetime
from zoneinfo import ZoneInfo
import threading
import time
import pytest
import adaptive_scan as a
import daily_settlement_guard as g
import market_scanner as m
import nova_v584_pattern_scan as p

def test_adaptive_limits_and_error_downgrade():
    low=(0.,0.,.15,.4);later=(10.,.3,.15,.4)
    assert a.choose_workers(4,5,low,later)==5
    assert a.choose_workers(5,5,low,(10.,1.4,.15,.4))==4
    assert a.choose_workers(5,5,low,(10.,.1,.15,.85))==4
    assert a.choose_workers(5,5,low,later,errors=1)==4
    assert a.choose_workers(5,5,low,later,provider_errors=1)==4
    assert a.choose_workers(5,5,None,None)==2
    assert a.choose_workers(1,5,low,later,errors=1)==1

def test_five_worker_bound_and_order():
    lock=threading.Lock();running=0;peak=0;tick=[0]
    def work(row):
        nonlocal running,peak
        with lock:
            running+=1;peak=max(peak,running)
        time.sleep(.015)
        with lock:running-=1
        return row*2
    def sample():
        tick[0]+=1
        return (float(tick[0]),0.,.15,.4)
    stats={}
    got=list(a.analyze_ordered(list(range(20)),work,lambda:None,cap=5,
             sample=sample,error_count=lambda:0,metrics=stats))
    assert [v for _,_,v,_ in got]==[i*2 for i in range(20)]
    assert peak==5 and stats['peak_workers']==5

def test_parallel_cancellation_does_not_submit_remaining_batches():
    stop=threading.Event();seen=[]
    def check():
        if stop.is_set():raise m.MarketScanError('cancelled','fixture')
    def work(row):seen.append(row);stop.set();return row
    with pytest.raises(m.MarketScanError):
        list(a.analyze_ordered(list(range(20)),work,check,cap=5,
             sample=lambda:None,error_count=lambda:0))
    assert len(seen)<=2

def test_distinct_regular_reference_keys_overlap_and_same_key_reuses(monkeypatch):
    day=date(2026,11,25);codes=['005930','000660']
    while g._regular_key_lock((codes[0],day.isoformat())) is g._regular_key_lock((codes[1],day.isoformat())):
        codes[1]=str(int(codes[1])+1).zfill(6)
    barrier=threading.Barrier(2);calls=[]
    monkeypatch.setattr(g,'_REGULAR_CACHE',{})
    monkeypatch.setattr(g,'_REGULAR_DIAGNOSTICS',{})
    def reference(api,code,d):
        calls.append(code);barrier.wait(timeout=2);return {'code':code}
    monkeypatch.setattr(g,'regular_reference',reference)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[pool.submit(g.cached_regular_reference,None,c,day) for c in [*codes,codes[0]]]
        assert [f.result(timeout=4)['code'] for f in futures]==[*codes,codes[0]]
    assert sorted(calls)==sorted(codes)

@pytest.mark.parametrize('pattern_only',[False,True])
def test_sequential_and_parallel_rank_outputs_identical(monkeypatch,pattern_only):
    day='20261203'
    rows=[dict(symbol=str(i+1).zfill(6)+'.KS',name=str(i),market='kospi',selection_lane='유동성') for i in range(10)]
    class Client:
        def candidate_dates(self,now):return [day]
        def fetch_day(self,date,market):return rows
    monkeypatch.setattr(m,'screen',lambda x:(rows,{}))
    monkeypatch.setattr(m,'select_deep_candidates',lambda x,d:rows)
    monkeypatch.setattr(m,'evaluate_candidate',lambda row,detail,asof:(None,'fixture'))
    monkeypatch.setattr(m,'classify_rejection',lambda d,asof:('TECHNICAL_NOT_BUY','fixture'))
    monkeypatch.setattr(m,'interest_candidate',lambda *args:None)
    monkeypatch.setattr(p,'candidate',lambda row,detail,d,e:({'symbol':row['symbol'],'score':float(row['name']),'asof':d,'research_only':True,'not_actionable':True},None))
    def work(symbol,d):return {'symbol':symbol,'last_completed_bar':d}
    kw=dict(market='kospi',api_key='fixture',client=Client(),depth=24,
            analyze=lambda s:{},analyze_asof=work,pattern_only=pattern_only,
            now=datetime(2026,12,4,10,tzinfo=ZoneInfo('Asia/Seoul')))
    one=m.run_market_scan(**kw,parallel_cap=1)
    five=m.run_market_scan(**kw,parallel_cap=5)
    one.pop('parallel_execution');five.pop('parallel_execution')
    assert one==five

def test_default_cap_two_and_configuration(monkeypatch):
    monkeypatch.delenv('NOVA_SCAN_MAX_WORKERS',raising=False)
    assert a.configured_cap()==2
    monkeypatch.setenv('NOVA_SCAN_MAX_WORKERS','5')
    assert a.configured_cap()==5
    monkeypatch.setenv('NOVA_SCAN_MAX_WORKERS','bad')
    assert a.configured_cap()==1

def test_rolling_refills_before_slowest_candidate_finishes():
    slow=threading.Event();third=threading.Event()
    def work(row):
        if row==0:
            assert third.wait(2),'batch barrier still blocking'
            slow.set()
        if row==2:
            assert not slow.is_set()
            third.set()
        return row
    result=list(a.analyze_ordered(list(range(6)),work,lambda:None,cap=2,
                                 sample=lambda:None,error_count=lambda:0))
    assert all(e is None for _,_,_,e in result)
    assert [v for _,_,v,_ in result]==list(range(6))

def test_scan_kis_serial_and_compute_overlap(monkeypatch):
    monkeypatch.setattr(a,'_NEXT_START',0.)
    monkeypatch.setattr(a,'MIN_INTERVAL',.005)
    lock=threading.Lock();active=0;peak=0;arrivals=[]
    cpu_started=threading.Event();io_during_cpu=threading.Event()
    def work(row):
        nonlocal active,peak
        if row==1:assert cpu_started.wait(2)
        with a.scan_transport():
            with lock:
                active+=1;peak=max(peak,active);arrivals.append(time.monotonic())
            time.sleep(.015)
            with lock:active-=1
            if row==1 and cpu_started.is_set():io_during_cpu.set()
        with a.scan_compute():
            if row==0:
                cpu_started.set()
                assert io_during_cpu.wait(2)
        return row
    metrics={}
    result=list(a.analyze_ordered([0,1],work,lambda:None,cap=2,metrics=metrics,
                                 sample=lambda:None,error_count=lambda:0))
    assert all(e is None for _,_,_,e in result)
    assert peak==1 and len(arrivals)==2
    assert arrivals[1]-arrivals[0]>=.019
    assert metrics['kis_calls']==2 and metrics['completed']==2
    assert metrics['compute_seconds']>0 and metrics['kis_transport_seconds']>0

def test_no_extra_transport_wait_outside_scan(monkeypatch):
    monkeypatch.setattr(a,'_NEXT_START',time.monotonic()+100)
    with a.scan_transport():pass
    with a.scan_compute():pass

