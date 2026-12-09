"""Synthetic full-scale timing of actual evolution observation, no DB/network.
Only panel identity is substituted; real reviewed dates, masks, segments,
prefix hashes and report validation are exercised. Not independent evidence.
"""
from datetime import date,datetime,time
from time import perf_counter
from unittest.mock import patch
import json
import numpy as np
import pandas as pd
from krx_publication import KST
from nova_atr_reviewed_calendar import reviewed_sessions
import nova_evolution_forward_batch as batch
import nova_evolution_forward_contract as contract

def main():
    ds=list(reviewed_sessions(date(2023,11,27),contract.ANCHOR))
    days=[d.strftime("%Y%m%d") for d in ds[:-1]]
    assert ds[-1]==contract.ANCHOR and len(days)>=729
    chosen={m:[f"{m}{i:04d}" for i in range(400)] for m in batch.PANEL_SHA}
    def check(m,codes):
        if len(codes)!=400 or set(codes)!=set(chosen[m]):raise ValueError("FIXTURE_PANEL")
    frames={};index={}
    for m,codes in chosen.items():
        n=len(days);total=n*len(codes)
        px=np.full(total,100.);vol=np.full(total,1000.)
        op=px.copy();hi=px+1.;lo=px-1.;delta=np.zeros(total)
        for i in range(0,len(codes),2):
            k=(i+1)*n-1
            px[k]=103.;hi[k]=104.;vol[k]=1500.;delta[k]=3.
        frames[m]=pd.DataFrame(dict(code=np.repeat(codes,n),day=np.tile(days,len(codes)),
            open=op,high=hi,low=lo,close=px,vol=vol,delta=delta,shares=10000.,cap=px*10000.))
        index[m]=dict.fromkeys(days,100.)
    proofs=[[d,"a"*64] for d in days if d>"20261125"]
    now=datetime.combine(ds[-1],time(8,40),KST)
    opening=datetime.combine(ds[-1],time(9),KST)
    with patch.object(batch,"verify_panel",check),patch.object(contract,"verify_panel",check):
        t=perf_counter()
        result=batch.prepare(frames,index,ds,now,opening,chosen,proofs)
        prepared=perf_counter()
        _,_,packed,h=batch.validate(result)
        checked=perf_counter()
    counts={m:len(q["receipts"]) for m,q in result["reports"].items()}
    signals={m:sum(bool(r["arms"]) for r in q["receipts"]) for m,q in result["reports"].items()}
    arms=sum(len(r["arms"]) for q in result["reports"].values() for r in q["receipts"])
    assert counts=={m:400 for m in chosen} and signals=={m:200 for m in chosen} and arms==1200
    assert all(not q["unavailable"] for q in result["reports"].values())
    elapsed=checked-t
    print("EVOLUTION_FULL_PANEL_OFFLINE "+json.dumps(dict(symbols=sum(counts.values()),bars_per_symbol=len(days),rows=sum(map(len,frames.values())),
        prepare_seconds=round(prepared-t,3),validate_seconds=round(checked-prepared,3),total_seconds=round(elapsed,3),
        receipt_bytes=len(packed),signal_symbols=sum(signals.values()),arms=arms,under_90s_compute_budget=elapsed<90,
        real_database_clock_verified=False,provider_calls=0,orders_enabled=False,signal_authorized=False,synthetic=True)),flush=True)
    # Leave at least 30 seconds of the existing 120s receipt-age budget for
    # transport/clock variation. This is a CI screening threshold, not SLA.
    if elapsed>=90:raise ValueError("OFFLINE_COMPUTE_BUDGET")
if __name__=="__main__":main()
