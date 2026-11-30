# NOVA release stabilization — strategy freeze / 2026-12-01

Status: research-only. This file is a proposed acceptance protocol, not a claim of independent validation or a newly enabled collection process.

## Frozen candidate definitions

- ATR baseline: existing historical ATR selection, not a new live ranking.
- Strict composite: the three conjunctions documented in composite_atr_20261201.md.
- MACD expansion: strict OR at least two baseline conditions AND rising MACD histogram, as documented in expanded_atr_20261201.md.
- Extension groups: frozen descriptive strata per trend_extension_audit_20261201.md; no rejection rule.
- Repeated PRO bonus, blanket chase filter, alternative threshold search: HOLD.

## Acceptance checklist

1. Preserve live engine, order settings, scheduling, and existing signal semantics; candidate tags must be research-only.
2. Freeze rule version, candidate universe, observation time, source, signal date, rejection reason, and feature values before outcomes are known. Store a verifiable immutable commitment separately from the outcome calculation.
3. Use a verified observed-session calendar, point-in-time universe, corporate-action review, positive valid OHLC and share-count continuity. Fail closed if the required input or date is unknown. Distinguish missing, ineligible, and no signal.
4. Use next-session open and fifth-session close for the frozen research comparison, costs 0.6% each side, success net >=3% with drawdown <5%, risk net <=-5% or drawdown >=5% or unknown. No claim of realized fill. Report all selections, known outcomes, unknowns, success capture, risk, known mean and unknown-as-total-loss stress mean.
5. Compare on the same observation dates, equal capital/capacity and separately by symbol/date/regime. Report clustering and uncertainty; do not use overlapping events as independent evidence.
6. A future prospective review should have at least 20 completed observation sessions before a preliminary check and a target of 60 for a fuller review; extend if candidate coverage is inadequate. These are proposed review windows, not a performance guarantee or an automatic approval threshold. Fix adequacy, risk tolerance and comparison method before evaluating outcomes. If evidence remains inconclusive, HOLD.
7. For release: CI passing, reviewed diff, same commit on Render, live service and startup/read-only smoke evidence. Browser/mobile behavior must be separately checked; a deployment state alone is not an end-to-end test.

## Scope of this change

One static Korean research comparison panel and this checklist. Historical numbers are transcribed from the prior committed research reports, not recomputed in this change. No new database writes, scheduler, market orders, live scoring, API traffic, or proof of forecast accuracy. No change to ranking, signal thresholds or risk filters. Further implementation of prospective collection/commitment remains open; existing canceled reservations are not reactivated.
