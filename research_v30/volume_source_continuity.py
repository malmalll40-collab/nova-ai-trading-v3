"""Fail-closed historical/forward source continuity check; no network, writes or orders.

Input calendars and inventory attestations must be independently authenticated by
the caller. This module deliberately never resolves contradictory index values.
"""
from datetime import date
from decimal import Decimal, InvalidOperation

MARKETS=("KOSPI","KOSDAQ")
def audit(sessions, stock_counts, index_sources):
    days=list(sessions)
    if not days or days!=sorted(set(days)) or any(date.fromisoformat(d).isoformat()!=d for d in days):
        raise ValueError("invalid ordered ISO session calendar")
    dayset=set(days)
    if not isinstance(index_sources,dict) or len(index_sources)<2:
        raise ValueError("at least two named index sources required")
    missing_stocks=[]; missing_indices=[]; mismatches=[]; uncorroborated=[]
    for d in days:
        for market in MARKETS:
            key=(d,market)
            n=stock_counts.get(key,0)
            if type(n) is not int or n<0:
                raise ValueError("invalid stock count")
            if not n: missing_stocks.append(dict(day=d,market=market))
            values={}
            for source, rows in index_sources.items():
                if key not in rows:continue
                try:v=Decimal(str(rows[key]))
                except (InvalidOperation,ValueError):raise ValueError("invalid index close") from None
                if not v.is_finite() or v<=0:raise ValueError("invalid index close")
                values[source]=v
            if not values:missing_indices.append(dict(day=d,market=market))
            elif len(set(values.values()))>1:
                mismatches.append(dict(day=d,market=market,values={k:str(v) for k,v in values.items()}))
            elif len(values)<2:uncorroborated.append(dict(day=d,market=market))
    blocked=bool(missing_stocks or missing_indices or mismatches)
    return dict(status="BLOCKED_SOURCE_GAPS_OR_CONFLICTS" if blocked else "LOCAL_COVERAGE_OK_EXTERNAL_VERIFICATION_REQUIRED",
                missing_stock_market_days=missing_stocks,missing_index_market_days=missing_indices,
                index_conflicts=mismatches,uncorroborated_index_market_days=len(uncorroborated),
                inventory_verified=False,calendar_verified=False,prospective_activation=False,orders_enabled=False)

def self_test():
    days=["2026-11-25","2026-11-26","2026-11-27"]
    counts={(d,m):100 for d in (days[0],days[2]) for m in MARKETS}
    old={(d,m):"100.0" for d in days for m in MARKETS}
    new={(days[2],m):"102.0" for m in MARKETS}
    r=audit(days,counts,{"archive_index":old,"api":new})
    assert r["status"]=="BLOCKED_SOURCE_GAPS_OR_CONFLICTS"
    assert len(r["missing_stock_market_days"])==2 and len(r["index_conflicts"])==2
    assert not r["prospective_activation"]
    for m in MARKETS:counts[days[1],m]=100;new[days[2],m]="100"
    r=audit(days,counts,{"archive_index":old,"api":new})
    assert r["status"]=="LOCAL_COVERAGE_OK_EXTERNAL_VERIFICATION_REQUIRED"
    assert r["uncorroborated_index_market_days"]==4 and not r["calendar_verified"]
    try:audit(days,counts,{"a":old,"b":{(days[2],"KOSPI"):"NaN"}})
    except ValueError:pass
    else:raise AssertionError("invalid close accepted")
    print("Source continuity checks passed (synthetic only).")
if __name__=="__main__":
    self_test()
