# 2026-12-08 bounded batch audit (research only)
## Actual private archive examination
All 9,908 manifest-listed compressed members of 11 annual archives were individually hashed and decompressed; service/date identity, row counts and archive membership matched after correctly treating empty_unverified responses as manifest members. 416 stock/index empty responses remain unverified, not automatically holidays. ETF 2,608 response dates, 2,450 dates with nonempty prices, 158 without; 1,633,189 ETF rows, 101,218 no-price rows. Nonempty price is not proof of valid adjusted price. Historical stock rows 4,030,915; index rows 149,429. Recent CSV stock archive separately read in full: 1,995,617 rows, 729 observed dates. No independent inventory/adjustment certification or training authorization. Private sources not added to repository.
## New exploratory disjoint historical stock panel
Fixed existing SHA256 ordering NOVA_REBOUND_FIXED_V1, select ranks 201–260 per market from first observed 2016-11-28 stock membership. 1,721 observed index dates through 2023-11-24; strict consecutive price/share segments, 145 warmup, prior-session index rebound regime, existing entry conditions, same-panel peer median excluding self (minimum 16), fixed 1.2x volume, non-overlap per segment/method, next open to fifth close. Costs 15bp/side base, 30bp/side stress. Prior dates have been studied; no independent temporal holdout. Results from actual local replay, not yet a CI reproduction:
| Market | Method | Eligible matched opportunities | Entries | Mean net % | Stress % |
|---|---|---:|---:|---:|---:|
| KOSPI | base | 10807 | 212 | -0.1497 | -0.4488 |
| KOSPI | rs | 10807 | 175 | -0.1699 | -0.4690 |
| KOSPI | volume | 10807 | 154 | -0.2254 | -0.5243 |
| KOSPI | both | 10807 | 127 | -0.2517 | -0.5505 |
| KOSDAQ | base | 8024 | 93 | 0.0444 | -0.2553 |
| KOSDAQ | rs | 8024 | 76 | -0.0770 | -0.3763 |
| KOSDAQ | volume | 8024 | 74 | 0.0221 | -0.2775 |
| KOSDAQ | both | 8024 | 63 | 0.1372 | -0.1627 |
No candidate passes stress-cost robustness; do not promote or loosen live thresholds.
## ETF / stock publication status
Read-only Neon check: latest stock Dec 7, 2772 rows; latest ETF Nov 26, 1191 rows, only Dec 7 STORED pilot receipt. Dec 8 catch-up receipt absent; Render log query returned no matching route log; exact cause not established. Workflow intentionally begins continuous ETF slots Dec 10; Dec 8–9 fixed catch-up still separately gated. No collection configuration or schedule changed, no historical date backdating. Freshness CLI added for publication-aware metadata diagnosis.
