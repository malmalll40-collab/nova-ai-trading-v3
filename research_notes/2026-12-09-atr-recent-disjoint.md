# Recent three-year frozen ATR reversal: disjoint sample extension
Read-only actual local replay of the same 2023-11-27–2026-11-25 stock ZIP (SHA256 b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753), 729 observed sessions. Existing first-date SHA256 ranking, ranks 101–200 per market, disjoint from original ranks 1–100. Same strategy code and thresholds, no optimization. 1967 anchors, 770 touches in additional panel; combined 3879 anchors, 1485 touches. Same dates already researched, not independent temporal holdout. Recent market-index stage table had no rows in requested period, so regime and index-relative comparison unavailable in this replay.
| Panel | Strategy | Completed trades | Mean net % | Stress % |
|---|---|---:|---:|---:|
| Original 200 | limit |670|0.3753|0.0747|
| Original 200 | next open |575|0.6334|0.3320|
| Original 200 | confirm |348|0.7913|0.4894|
| Original 200 | split |348|0.7108|0.4091|
| Additional 200 | limit |726|0.6043|0.3029|
| Additional 200 | next open |632|1.0714|0.7686|
| Additional 200 | confirm |414|1.4305|1.1267|
| Additional 200 | split |414|1.1391|0.8362|
| Combined 400 | limit |1396|0.4944|0.1934|
| Combined 400 | next open |1207|0.8628|0.5606|
| Combined 400 | confirm |762|1.1386|0.8356|
| Combined 400 | split |762|0.9435|0.6411|

Confirm: original KOSPI 199 trades +0.0408% net, -0.2588% stress; original KOSDAQ 149 +1.7936%, +1.4887%. Additional KOSPI 252 +1.7661%, +1.4612%; additional KOSDAQ 162 +0.9085%, +0.6063%. Combined KOSPI 451 +1.0048%, +0.7023%; KOSDAQ 311 +1.3326%, +1.0290%. Pooled win rate 39.895%, original target reach 20.735%; 65 unresolved exits excluded, worst completed trade -29.5387%. Costs 15/30bp each side; not portfolio returns, independent forward performance or validated fills. No production activation. Replay command uses separate research helper with original model.
