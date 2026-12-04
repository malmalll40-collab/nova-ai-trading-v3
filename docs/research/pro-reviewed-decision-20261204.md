# PRO research decision — 2026-12-04 KST

Status: HOLD all new selection/filter variants. No decision, ranking, order, or operational threshold changes. Do not continue tuning the reviewed archive solely to improve reported metrics.

## Reproducible reviewed evidence
Historical cutoff 2026-11-27, 2,001,160 rows, 731 sessions including warmup, 582 evaluation sessions, five-session outcome, 60 bps per side. All periods have been reviewed; none is an independent holdout. "Clean" and adverse are the existing comparison definitions, not generic positive/negative return.

PR180 main run 47245711970, artifact 15793921695, ZIP SHA-256 5fe2aced94ab5c600e846c39b7f8e9184fb4cb84d001db4b1337451d00c73a01. Archive and JSON opened, digest checked.

| All reviewed | Signals | Clean | Adverse conservative | Unknown | Known mean net % | Stress mean net % (unknown -100%) | Stress per available slot % |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original PRO |90|39|25|0|2.7496|2.7496|0.2126|
| Add persistent ATR |129|52|34|1|3.1531|2.3534|0.2608|
| Prior-evidence gate |94|40|26|1|2.7671|1.6739|0.1352|

| 2026 reviewed | Signals | Clean | Adverse conservative | Unknown | Known mean net % | Stress mean net % | Stress per available slot % |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original PRO |15|10|2|0|6.9257|6.9257|0.2394|
| Add persistent ATR |26|14|5|1|5.7578|1.6902|0.1013|
| Prior-evidence gate |19|11|3|1|6.3206|0.7248|0.0317|

Slot metrics are matched opportunity diagnostics, not portfolio returns. Unknown -100% is a conservative stress assumption, not an observed loss. The gate allowed 4 of 39 extra candidates, all in 2026; 1 clean, 1 unknown. Insufficient evidence 386 of 582 sessions. Neither addition variant passes recent stress comparison. No threshold relaxation or post-hoc optimization.

PR171 report artifact 15783435293 ZIP SHA-256 8ea92fb515608628df786be3312c0bdc6fd742755626e09f6e43b235b93cebd8 independently opened and checked: four pattern counts 10/18/19/43, clean 1/8/7/23, descriptive prior evidence 11 of 90, insufficient 79. Calibration pooled Brier .210421 vs shrink .212690 vs group .216104. No individual probability claim.

## Next evidence boundary
Preserve existing NOVA-POST-RELEASE-FORWARD-20261204-01 protocol, start Dec 8, prior-session features, 12–14 KST decision, next-session hypothetical entry. Do not retrospectively create receipts or reinterpret old protocol. This protocol is observational, not formal independent proof; verified calendar/inventory and external timestamp are still missing. Require prospective evidence and comparable cost/risk/opportunity metrics before considering promotion; no relaxation of existing sample floors.

## Collection checkpoint
At 14:20 KST Dec 4, dedicated stage latest Dec 2, general archive Dec 3 absent, post-release observations zero (protocol not started). Research window ledger last attempt Dec 3 22:32, recovery Dec 4 06:26 PUBLICATION_PENDING; ordinary archive last run Dec 3 23:42 FAILED. No new attempt in either ledger during the newly configured morning collection windows today. Schedule run lookup for current and prior relevant commits returned none; this does not prove scheduler disablement or provider failure today. Investigate scheduler delivery independently from provider publication. Do not reset exhausted ledgers or invent a successful retrieval. Use permitted next scheduled collection and validate archive/source parity before bridging any recovered data. Dec 3 remains excluded until verified.
