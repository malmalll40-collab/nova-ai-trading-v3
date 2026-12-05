# NOVA AAE long-horizon V2 — draft, not activated

## Purpose
The frozen V1 pilot (2026-12-07 through 2026-12-29 decision days) has 16 planned decision sessions, 12 maturity-capable sessions with the existing calendar, and 11 sessions clear of the stricter calendar extension guard. Its 30-day offline review minimum and 60-day exploratory uncertainty minimum cannot be reached. Preserve all V1 code, evidence, receipts and dates; do not extend or relabel V1 evidence retroactively.

## Proposed independent protocol
- Separate V2 protocol identifier, immutable pre-registered manifest, commit SHA, parameter hash, source identity, calendar hash, fixed first/last decision and maturity sessions.
- Proposed fixed 90 consecutive decision sessions, plus at least six later sessions. Start only after a verified exchange calendar, publication rules, storage budget and complete implementation are independently checked. Dates must be frozen before the first decision; no optional stopping or performance-based extensions.
- Freeze ATR, ENERGY, PRO and PPS variants and 5-session holding/cost assumptions before activation; no retrospective V2 receipt creation. Keep any newly fitted Hybrid strategy in a separately registered cohort.
- Capture genuine pre-open receipts with externally checked timestamp, decision and entry identity, input hash, exact code and parameters. Missing or late receipts remain missing; zero-signal days require genuine receipt evidence. Outcome data must use only five exact subsequent sessions; unknown remains unknown.
- Separate V2 identifiers/storage keys and evidence ledger from V1. Use explicit append-only permissions, duplicate detection, immutable replay/readback, bounded storage and non-sensitive logs. Verify backup restoration offline first.
- Reuse existing collection infrastructure only if isolation and capacity tests pass; no new scheduler, provider calls, writes, or automated training are authorized by this draft.

## Evaluation
- Primary comparison: paired decision-day two-slot stressed-return sensitivity versus ATR, including no-signal zero; unknown selected outcomes penalized in the sensitivity only, not represented as realized portfolio returns.
- Secondary diagnostics: positive-return share, conservative downside, sample counts, coverage, market-regime concentration. Report all five challengers and denominator definitions.
- At least 30 matured days, 50 known outcomes in each compared lane, 95% coverage and all existing review gates remain necessary for offline review, not promotion. Require a fixed final evaluation for comparative claims; interim monitoring is descriptive and cannot tune parameters.
- Exploratory uncertainty after 60 matured days: paired circular block bootstrap, 5 and 10 decision-day blocks, 4,000 draws, nominal one-sided alpha .01 per challenger; report both bounds and the more conservative bound. These are provisional choices, not established coverage guarantees. Validate with simulations including overlapping horizons, serial dependence, heavy tails, missingness and regime shifts before any confirmatory claim. Do not treat bootstrap output as proof of profitability.
- No live changes, automated training, promotion, rollback or orders based on V2 observations. Offline review and a subsequent independent holdout are required for any fitted strategy.

## Historical hypothesis (separate from V2)
Test whether learning on the earlier seven years improves the subsequent three years relative to a frozen non-learning baseline. Freeze chronology and feature availability, use purged/embargoed time-ordered training-only selection, and report paired fixed-horizon performance, regime and survivorship coverage. If the recent three years already informed development, label them retrospective, not untouched holdout. Never use V2 observations to revise and then re-evaluate the same V2 cohort.

## Activation gates (all open)
1. Verify official session calendar and publication cutoff, including exceptional sessions.
2. Verify existing collection path, receipt deadlines and separate immutable evidence identities.
3. Validate capacity, least-privilege storage and independent restoration.
4. Test causal windows, missing/late receipts, protocol mismatch, exact maturity, capacity and statistical simulations.
5. Freeze versioned manifest and evaluation rules before first decision; check actual deployment separately.

Status: draft only; no dates, schedule, DB schema, runtime or operating signals changed. The 90-day horizon and uncertainty choices are provisional research design decisions, not empirical sample-size estimates.
