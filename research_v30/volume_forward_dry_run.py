"""Connect frozen feature output to the frozen selector, research dry run only.
No receipts, external data acquisition, authentication, or trading.
"""
from datetime import datetime
import numpy as np
import pandas as pd
from research_v30.volume_forward_features import build
from research_v30.volume_persistence_forward_selector import select

FIELDS={"day","code","core","turnover_log","atr_pct","rvol_now","volume_persistence"}

def select_frame(day, frame):
    if len(day)!=8 or not day.isascii() or not day.isdigit():
        raise ValueError("expected YYYYMMDD")
    iso=datetime.strptime(day,"%Y%m%d").date().isoformat()
    if set(frame.columns)!=FIELDS or frame.columns.duplicated().any():
        raise ValueError("unexpected feature schema")
    if not frame.day.eq(day).all():
        raise ValueError("feature session mismatch")
    rows=[]
    for row in frame.to_dict("records"):
        if type(row["core"]) not in (bool,np.bool_) or not isinstance(row["code"],str):
            raise ValueError("invalid feature identity")
        p=row["volume_persistence"]
        if isinstance(p,(bool,np.bool_)) or not isinstance(p,(int,float,np.integer,np.floating)) or not np.isfinite(p) or p!=int(p):
            raise ValueError("nonintegral persistence")
        for k in ("turnover_log","atr_pct","rvol_now"):
            if isinstance(row[k],(bool,np.bool_)) or not isinstance(row[k],(int,float,np.integer,np.floating)):
                raise ValueError("invalid numeric feature")
            row[k]=float(row[k])
        row["volume_persistence"]=int(p)
        row["core"]=bool(row["core"])
        row["day"]=iso
        rows.append(row)
    out=select(iso,rows)
    out["status"]="DRY_RUN_UNVERIFIED"
    out["activation_authorized"]=False
    return out

def dry_run(raw, indices, days, day):
    if not days or days[-1]!=day:
        raise ValueError("calendar must end on signal date")
    features=build(raw,indices,days)
    return select_frame(day,features.loc[features.day.eq(day)])

def self_test():
    day="20261127"
    a=dict(day=day,code="000001",core=True,turnover_log=20.,atr_pct=.04,rvol_now=1.,volume_persistence=2.)
    b=dict(a,code="000002",turnover_log=19.,atr_pct=.05)
    c=dict(a,code="000003",turnover_log=18.)
    result=select_frame(day,pd.DataFrame([c,b,a]))
    assert result["baseline"]==["000001","000002"] and result["challenger"]==["000001"]
    assert result["day"]=="2026-11-27" and not result["receipt_verified"] and not result["activation_authorized"] and not result["orders_enabled"]
    assert select_frame(day,pd.DataFrame(columns=sorted(FIELDS)))["baseline"]==[]
    for row in (dict(a,volume_persistence=1.5),dict(a,day="20261126"),dict(a,core="True"),dict(a,rvol_now="1"),dict(a,r5=3),dict(a,code="1")):
        try:
            select_frame(day,pd.DataFrame([row]))
        except ValueError:
            pass
        else:
            raise AssertionError("accepted invalid feature")
    # Synthetic end-to-end feature path, two complete markets and no outcomes.
    from research_v30.volume_forward_features import FIELDS as RAW_FIELDS
    from datetime import date,timedelta
    dates=[(date(2025,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(160)]
    raw=[]; indices=[]
    for i,d in enumerate(dates):
        close=1000+i*3
        for market,code in (("KOSPI","000001"),("KOSDAQ","000002")):
            raw.append([market,d,code,close,3,close-1,close+10,close-10,1000,close*1000,close*10000,10000])
            indices.append({"day":d,"market":market,"close":1000+i})
    r=dry_run(pd.DataFrame(raw,columns=RAW_FIELDS),pd.DataFrame(indices),dates,dates[-1])
    assert r["eligible_count"]==2 and r["status"]=="DRY_RUN_UNVERIFIED"
    print("Frozen feature-selector adapter tests passed (synthetic only).")

if __name__=="__main__":
    self_test()
