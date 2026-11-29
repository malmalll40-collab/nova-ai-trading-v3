"""Frozen prospective research selector. No network, orders or outcomes."""
import math
import re
from datetime import date

FIELDS = {"day", "code", "core", "turnover_log", "atr_pct", "rvol_now", "volume_persistence"}

def select(day, eligible_rows):
    """Accept complete eligible universe from separately verified frozen features.
    Caller must verify inventory, date, feature hashes and durable receipt.
    Reject extra fields (including future labels), invalid values and duplicates.
    An empty verified universe returns no signals, not a missing-session receipt.
    """
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError("invalid session")
    rows = list(eligible_rows)
    seen = set()
    for row in rows:
        if set(row) != FIELDS or row["day"] != day:
            raise ValueError("invalid schema or date")
        code = row["code"]
        if not isinstance(code, str) or not re.fullmatch(r"[0-9A-Z]{6}", code) or code in seen:
            raise ValueError("invalid or duplicate code")
        seen.add(code)
        if type(row["core"]) is not bool:
            raise ValueError("invalid core flag")
        for key in ("turnover_log", "atr_pct", "rvol_now"):
            x = row[key]
            if type(x) not in (float, int) or not math.isfinite(x):
                raise ValueError("invalid feature")
        if not (row["turnover_log"] >= 0 and 0 < row["atr_pct"] <= .10 and row["rvol_now"] >= 0):
            raise ValueError("out of eligible range")
        n = row["volume_persistence"]
        if type(n) is not int or n not in range(4) or (row["rvol_now"] >= 1.2 and n == 0) or (row["rvol_now"] < 1.2 and n == 3):
            raise ValueError("invalid persistence")
    universe = sorted(rows, key=lambda x: (-x["turnover_log"], x["code"]))[:300]
    baseline = [r for r in universe if r["core"]][:2]
    challenger = [r for r in baseline if r["atr_pct"] <= .04 and r["volume_persistence"] >= 2 and r["rvol_now"] >= 1.0]
    return {"day": day, "eligible_count": len(rows), "scope_count": len(universe),
            "baseline": [r["code"] for r in baseline], "challenger": [r["code"] for r in challenger],
            "orders_enabled": False, "receipt_verified": False}

def self_test():
    day = "2026-12-01"
    def row(code, turnover=10, core=True, atr=.04, rv=1., n=2):
        return dict(day=day,code=code,core=core,turnover_log=turnover,atr_pct=atr,rvol_now=rv,volume_persistence=n)
    a,b,c = row("000001",atr=.041),row("000002"),row("000003")
    assert select(day,[c,b,a])["baseline"] == ["000001","000002"]
    assert select(day,[a,b,c])["challenger"] == ["000002"] # no replacement
    assert select(day,[row("000001",rv=.99)])["challenger"] == []
    assert select(day,[row("000001",n=1)])["challenger"] == []
    assert select(day,[])["baseline"] == []
    assert select(day,[row(f"{i:06}",turnover=1000-i,core=False) for i in range(300)]+[row("999999")])["baseline"] == []
    for rows in ([a,a], [dict(b,r5=3)], [dict(b,atr_pct=float("nan"))], [dict(b,day="2026-12-02")], [dict(b,core=1)], [dict(b,volume_persistence=3)]):
        try:
            select(day,rows)
        except ValueError:
            pass
        else:
            raise AssertionError("accepted invalid input")
    print("Frozen selector self-test passed (synthetic only).")

if __name__ == "__main__":
    self_test()
