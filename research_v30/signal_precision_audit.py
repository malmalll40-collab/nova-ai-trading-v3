"""Offline buy-signal audit, not a selector or a production approval gate.

CSV: fold,day,code,baseline,challenger,net5_pct,mae5_pct.
One row per eligible opportunity; selections must be frozen as of signal time.
Outcomes are next open to fifth close, net of specified costs; MAE measured
from entry with a consistent convention. Only fully elapsed horizons belong
in this input; missing outcomes remain unknown. Never put private CSV in git.
"""
import argparse
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

FIELDS = {"fold", "day", "code", "baseline", "challenger", "net5_pct", "mae5_pct"}
POLICIES = ("baseline", "challenger")

def number(value):
    if value is None or not str(value).strip():
        return None
    x = float(value)
    if not math.isfinite(x):
        raise ValueError("Nonfinite outcome")
    return x

def fraction(n, d):
    return n / d if d else None

def audit(rows, daily_cap=2):
    if type(daily_cap) is not int or daily_cap < 1:
        raise ValueError("Invalid cap")
    groups = defaultdict(list)
    seen = set()
    day_folds = {}
    counts = Counter()
    for row in rows:
        if not FIELDS <= row.keys():
            raise ValueError("Missing fields")
        day = date.fromisoformat(row["day"]).isoformat()
        code, fold = row["code"], row["fold"]
        if not code or not fold or (day, code) in seen:
            raise ValueError("Blank identifier or duplicate opportunity")
        seen.add((day, code))
        if day_folds.setdefault(day, fold) != fold:
            raise ValueError("Day appears in multiple folds")
        net, mae = number(row["net5_pct"]), number(row["mae5_pct"])
        if (net is not None and net < -100) or (mae is not None and not -100 <= mae <= 0):
            raise ValueError("Invalid return or MAE")
        known = net is not None and mae is not None
        clean = known and net >= 3 and mae > -5
        adverse = known and (net <= -5 or mae <= -5)
        selected = {}
        for p in POLICIES:
            if row[p] not in ("0", "1"):
                raise ValueError("Selection must be 0 or 1")
            selected[p] = row[p] == "1"
            counts[(day, p)] += int(selected[p])
            if counts[(day, p)] > daily_cap:
                raise ValueError("Daily recommendation cap exceeded")
        item = (day, known, clean, adverse, net, selected)
        groups[fold].append(item)
    if not seen:
        raise ValueError("Empty universe")

    def summarize(items):
        days = len({x[0] for x in items})
        wins = sum(x[2] for x in items)
        result = {}
        for p in POLICIES:
            chosen = [x for x in items if x[5][p]]
            n = len(chosen)
            k = sum(x[1] for x in chosen)
            w = sum(x[2] for x in chosen)
            a = sum(x[3] for x in chosen)
            signal_days = len({x[0] for x in chosen})
            result[p] = dict(
                signals=n, known=k, unknown=n-k, clean_winners=w, adverse=a,
                precision_conservative=fraction(w,n),
                precision_known=fraction(w,k),
                adverse_known=fraction(a,k),
                adverse_worst_case=fraction(a+n-k,n),
                unknown_fraction=fraction(n-k,n),
                known_winner_recall=fraction(w,wins),
                mean_net_known_pct=fraction(sum(x[4] for x in chosen if x[1]),k),
                signal_days=signal_days, eligible_days=days,
                day_coverage=fraction(signal_days,days),
                no_signal_days=days-signal_days,
            )
        b,c = (result[p] for p in POLICIES)
        bp,cp = b["precision_conservative"],c["precision_conservative"]
        return dict(opportunities=len(items), known_clean_opportunities=wins,
                    policies=result, precision_delta=None if bp is None or cp is None else cp-bp)

    pooled = [x for items in groups.values() for x in items]
    return dict(status="DESCRIPTIVE_ONLY_HOLD", orders_enabled=False,
                outcome="net5 >= 3% and MAE5 > -5%",
                adverse="net5 <= -5% or MAE5 <= -5%",
                daily_cap=daily_cap, pooled=summarize(pooled),
                folds={f:summarize(groups[f]) for f in sorted(groups)},
                limitations=["Input completeness, selection timing and cost basis require external verification.",
                             "Known-winner recall excludes unknown universe outcomes.",
                             "Eligible days are observed input days, not an independently verified calendar.",
                             "No independence, confidence interval, live accuracy or adoption claim."])

def self_test():
    def row(code, b, c, net, mae, day="2026-01-02", fold="A"):
        return dict(fold=fold,day=day,code=code,baseline=b,challenger=c,
                    net5_pct=net,mae5_pct=mae)
    rows = [row("1","1","1","3","-4"), row("2","1","0","",""),
            row("3","0","1","4","-5"), row("4","0","0","5","-1"),
            row("1","0","0","6","-2","2026-01-05")]
    a = audit(rows)["pooled"]
    b,c = (a["policies"][p] for p in POLICIES)
    assert b["precision_conservative"] == .5 and b["precision_known"] == 1
    assert b["adverse_worst_case"] == .5 and c["adverse_known"] == .5
    assert c["precision_conservative"] == .5 and a["precision_delta"] == 0
    assert c["known_winner_recall"] == 1/3 and c["no_signal_days"] == 1
    assert audit([row("1","0","0","3","-4")])["pooled"]["precision_delta"] is None
    for invalid in ([rows[0],rows[0]], [row("1","2","0","3","-4")],
                    [row("1","1","0","nan","-4")],
                    [row("1","1","0","3","1")],
                    rows[:2]+[row("5","1","0","1","-1")],
                    [rows[0],row("9","0","0","3","-4",fold="B")], []):
        try:
            audit(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid data accepted")
    print("Signal audit self-test passed (synthetic only).")

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv", nargs="?", type=Path)
    p.add_argument("--roundtrip-bps", type=int, choices=[60,120])
    p.add_argument("--self-test", action="store_true")
    args=p.parse_args()
    if args.self_test:
        self_test()
    else:
        if args.csv is None or args.roundtrip_bps is None:
            p.error("CSV and --roundtrip-bps required")
        with args.csv.open("r",encoding="utf-8-sig",newline="") as f:
            report=audit(csv.DictReader(f))
        with args.csv.open("rb") as f:
            report["input_sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
        report["declared_roundtrip_bps"]=args.roundtrip_bps
        print(json.dumps(report,indent=2,allow_nan=False))
