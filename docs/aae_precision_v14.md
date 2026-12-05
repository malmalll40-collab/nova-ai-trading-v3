# Precision Union V14 — blocked research only

V13 draft manifest SHA-256 is pinned in the research module. This change intentionally does not contain private stock data, fitted model coefficients, a schedule, DB credentials, or a live API route. Existing PPS prospective V1 and live signals are unchanged.

Local historical as-of reconstruction on 2026-09-30, 2026-10-07 and 2026-11-11 matched the existing V13 per-market top-300 candidate features (1,800 rows before global top-300), prediction values and all ten lane selections. Union counts 1, 1, 0. Four selected ATR candidates had exact ten-session path outcome parity. These are retrospective checks, not production or prospective evidence.

Existing PPS runtime uses the recent three-year archive, separately staged snapshots and a different index source and feature bridge. V13 uses full ten-year segment history, ETF-reported KOSPI200/KOSDAQ150 proxy, and its specific historical liquidity, eligibility, peer and early-feature equations. Do not substitute the existing PPS runtime without authenticated equivalent sources and parity tests.

Remaining gates: private runtime data access without public upload; continuous append-only authenticated stock and ETF proxy observations; official calendar and release timing; independent artifact timestamp verification; separate bounded append-only storage and recovery test; active manifest frozen before first receipt. Until then the preflight is unconditionally BLOCKED_RESEARCH_ONLY. No historical receipt creation, production model promotion or orders. The proposed 720-session horizon is provisional, not a power calculation.

Run python nova_aae_precision_research.py --test. The evaluator expects decision day plus ten exact later sessions supplied by a trusted adapter; validates identity and continuity, treats missing/discontinuous paths as unknown, handles same-day dual touches conservatively and gap stops at open. It does not authenticate calendar/inventory or actual execution. 
