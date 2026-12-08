# ATR recent 3-year regime, annual and concentration audit
Neon read-only two index copies: nova_krx_archive_v1.index_seed and public.nova_chart_index_seed_20261125; identical SHA256 65f04eed245d764cde4cbf8ac42e1a6b775ee6895dffdc80f873b459f0b1af81, 33511 bytes, 729 unique dates each market. Derived SQL regime sequence: lag(close,1)/lag(close,21)-1, >3% U, <-3% D, otherwise S, first 21 X. Ordered date SHA256 and both run-length decoded label hashes matched local stock ZIP exactly. Index provenance/adjusted prices/independent calendar not certified. This is anchor regime, not entry-day regime; no provider requests or operational changes.
Actual local replay 600 stocks (same fixed panels), 8856 method records, same 424 next-open/254 second-confirm base trades and 153/92 strength trades; 1118 completed first confirmations. JSON report SHA256 8bbcdc76e936ec344665d3ace3a47502a249b00343b88a9e58b0f5204c234dc8. 16 local focused tests passed including three new tests.
| Method | U n/stress% | S n/stress% | D n/stress% |
|---|---|---|---|
| First confirm |484/0.003|289/0.098|345/3.223|
| Retest next open |220/1.076|106/0.201|98/-0.646|
| Retest confirm |130/0.465|67/0.343|57/0.873|
| Strength next open |75/1.506|42/-0.279|36/0.575|
| Strength confirm |45/1.215|23/1.027|24/1.388|
| All-three next open |25/1.488|16/0.986|16/2.123|
| All-three confirm |17/0.158|10/1.571|11/4.635|
2024/2025/2026 stress: first -0.333/-0.304/+4.151, strength next -4.039/+1.462/+1.931, strength confirm -5.064/+2.273/+1.893. Annual attribution by anchor date. No independent time holdout; 2024 negative and 2026 censored, do not promote. First confirm unresolved exits 95 (80 D, 88 anchors in 2026), stress +1.021 completed-only, illustrative minus-100% missing exit sensitivity -6.891 overall/-16.207 D. Strength next 2 unresolved exits, stress +0.797, worst leave-one-stock +0.540, missing-exit sensitivity -0.504; strength confirm 3 unresolved, stress +1.213, worst leave-one-stock +0.802, missing sensitivity -1.983. Extreme scenario not forecast or rigorous bound with all costs. PPS table 590 dates July 2024–Dec 2026, 3700 rows on 265 nonempty dates; absence is not proof of eligibility/non-PPS. Core541 actual observations only 30 Nov25–Dec8 2026, too sparse for full-period hybrid; no exact joined hybrid measured. Need unresolved-exit attribution, point-in-time lane membership and independent future test before operational use.
