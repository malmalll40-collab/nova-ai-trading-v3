# ATR fixed candidates, disjoint 200-stock validation and PPS overlap
Actual local replay of the same pinned recent 3-year stock archive and recovered index seed. Ranks 301–400 per market, disjoint from all previous ATR panels (ranks 1–300). No changes to the frozen rules. Same historical dates, not an independent temporal holdout. The new CLI uses the same replay with explicit minimum panel size. Local result SHA256 38575fea5f4add93314c617857a120deaa3967c7980a4be8717117f7487d3cf2.
| Candidate | Resolved | Stress % | Unresolved exits |
|---|---:|---:|---:|
| First confirm |394|0.61991|29|
| First confirm + ret20>=0 |106|2.020685|4|
| Strong retest next open |54|1.704510|2|
| Strong retest confirm |35|2.077588|2|
| Strong retest next open + EMA20 slope>=0 |9|6.566284|0|
| Strong retest confirm + ret20>=0 |9|1.259007|2|
First-confirm ret20>=0: 106 resolved, win 50.94%, target 32.08%, worst -18.13%, 73 distinct symbols, leave-one-stock worst stress +1.528%; 2024 18/+2.0159%, 2025 62/-0.8542%, 2026 26/+8.8794%. Missing exit minus-100% sensitivity -1.6892%. Mature anchor cutoff 20260928: unfiltered first-confirm 385 resolved +0.7932% stress and 5 unknown exits; strong next 53/+1.8009%/0; strong second 35/+2.0776%/0. No independent future verification.
Read-only actual Neon PPS join using exact symbol and last completed signal-day, 126 mature-anchor valid modeled entry candidates for three previously prioritized conditions. 108 first-confirm ret20>=0, 9 strong next-open EMA slope>=0, 9 strong retest-confirm ret20>=0. All 126 had PPS date records; only one matched READY and nonempty pps_lanes (first-confirm, 2025-06-09, 015760.KS). Other two cohorts no matches. Missing row is not proof of ineligibility or non-PPS; a single overlapping observation cannot estimate incremental performance. Core541 historical observations previously only 30 records from 2026-11-25–12-08, outside this mature candidate window. Exact full 5-Core historical lane reconstruction remains unavailable. No substitute features or production signal changes. Keep #388 draft; no merge/deploy before morning pilot.