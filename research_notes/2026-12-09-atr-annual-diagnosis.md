# ATR annual diagnosis, maturity and pre-entry trend filters
Actual local replay with same 600 stocks, 729 observed dates and pinned stock/index seed. Report SHA256 017dce8316c428623a3618d07696450b485995e3eeeeb552c827b1416cf4bc88. Existing 1118/153/92 completed trades reproduced exactly. Unresolved first-confirm exits: 77 dataset end, 13 share-count changes, 2 price-link breaks, 3 invalid/zero-volume next row. Boundary classifications describe data, not confirmed corporate actions. Strong retest next-open unresolved 2 (1 dataset end, 1 invalid); second-confirm 3 (1 dataset end, 1 share change, 1 invalid).
For administrative censoring, require anchor <= 20260928 (40 subsequent observed sessions in global data), not future stock-segment length: first-confirm 1106 completed / 18 unresolved, stress +1.087%; strong next-open 151/1 +0.887%; strong second-confirm 92/2 +1.213%. Not independent holdout.
Fixed pre-entry filters: ATR14 / close <=5%, stock 20-session return >=0, EMA20 5-session slope >=0, low ATR + EMA slope. All use prior completed bar, no same-day info; computed only for valid modeled entries including unresolved exits. Excludes nonentries from filter groups.
| Filter | First confirm n/stress% | Strong next open n/stress% | Strong second confirm n/stress% |
|---|---|---|---|
| Base |1118/1.021|153/0.797|92/1.213|
| Low ATR |798/-0.087|131/0.403|78/0.519|
| Positive 20d return |315/1.955|32/1.278|32/2.245|
| Nonnegative EMA slope |141/0.294|26/2.383|20/1.876|
| Low ATR + EMA |95/0.241|22/1.092|16/-0.187|
2024 strong next open 20 stops/22 completed, zero targets; second-confirm 10 stops/12, zero targets. Median entry-prior EMA slope (5 sessions) strong next-open 2024 -1.670%, 2025 -0.933%, 2026 -0.688%; association not causal. Positive stock 20d return first-confirm stress 2024/25/26 -0.195/+0.783/+5.691, both panels +1.787/+2.328; unresolved 16. Strong next-open EMA slope filter stress +2.383% (26 trades, 2024 3 trades -2.695%), both panels positive, but small. No strategy solves 2024; do not optimize on this reused window or promote. All research only; no provider calls, no operating changes. Two new unit tests; local full replay completed, CI pending.
