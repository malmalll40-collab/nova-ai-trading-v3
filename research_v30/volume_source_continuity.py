"""Fail-closed historical/forward source continuity check; no network, writes or orders.

Input calendars and inventory attestations must be independently authenticated by
the caller. Contradictory values are blocked except the exact date-specific reviewed pair.
Original input mappings are never mutated.
"""
from datetime import date
from decimal import Decimal, InvalidOperation

MARKETS=("KOSPI","KOSDAQ")
# Reviewed evidence: volume_index_resolution_20261129.json. No generic overrides.
REVIEWED_CLOSES={("2026-11-27","KOSPI"):(Decimal("4792.19"),Decimal("4915.68")),
                 ("2026-11-27","KOSDAQ"):(Decimal("693.77"),Decimal("708.99"))}
def audit(sessions, stock_counts, index_sources):
    days=list(sessions)
    if not days or days!=sorted(set(days)) or any(date.fromisoformat(d).isoformat()!=d for d in days):
        raise ValueError("invalid ordered ISO session calendar")
    dayset=set(days)
    if not isinstance(index_sources,dict) or len(index_sources)<2:
        raise ValueError("at least two named index sources required")
    missing_stocks=[]; missing_indices=[]; mismatches=[]; uncorroborated=[]; resolved=[]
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
                pair=REVIEWED_CLOSES.get(key)
                if pair and set(values)=={"archive_index","api"} and (values["archive_index"],values["api"])==pair:
                    resolved.append(dict(day=d,market=market,legacy=str(pair[0]),selected=str(pair[1]),evidence="volume_index_resolution_20261129.json"))
                else:
                    mismatches.append(dict(day=d,market=market,values={k:str(v) for k,v in values.items()}))
            elif len(values)<2:uncorroborated.append(dict(day=d,market=market))
    blocked=bool(missing_stocks or missing_indices or mismatches)
    return dict(status="BLOCKED_SOURCE_GAPS_OR_CONFLICTS" if blocked else "LOCAL_COVERAGE_OK_EXTERNAL_VERIFICATION_REQUIRED",
                missing_stock_market_days=missing_stocks,missing_index_market_days=missing_indices,
                index_conflicts=mismatches,resolved_index_conflicts=resolved,uncorroborated_index_market_days=len(uncorroborated),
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
    old={(days[2],m):str(REVIEWED_CLOSES[days[2],m][0]) for m in MARKETS}
    new={(days[2],m):str(REVIEWED_CLOSES[days[2],m][1]) for m in MARKETS}
    r=audit([days[2]],counts,{"archive_index":old,"api":new})
    assert len(r["resolved_index_conflicts"])==2 and not r["index_conflicts"] and not r["prospective_activation"]
    new[days[2],"KOSPI"]="4915.69"
    assert len(audit([days[2]],counts,{"archive_index":old,"api":new})["index_conflicts"])==1
    print("Source continuity checks passed (synthetic and exact reviewed cases).")
if __name__=="__main__":
    self_test()
