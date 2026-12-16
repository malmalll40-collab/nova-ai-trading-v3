# Adaptive multifactor research V1
Source inventory checked: existing Neon archive has one manifest, 74 chunks,
8 verified-member rows, one index seed row. Reuse strict archive restoration,
panel hash validation and index seed validation under the existing read-only
nova_atr_source_reader. Actual data replay not yet performed at design time.
The first phase deliberately uses 729 archived sessions and the fixed 400+400
cohort rather than claiming ten-year coverage. Historical universe and corporate
action adjustment are not independently verified. Gaps/splits are not bridged.
Keep unknown outcomes in selected counts and report an explicit -100% stress
sensitivity; it is not an estimate of actual loss. No raw symbols or data exported.

Compare equal matched market-days, one pick per market/day: 20-session momentum,
pooled ridge, regime-specific ridge (pooled fallback), and regime-specific
ridge plus shrunk historical symbol residual. Existing NOVA production engines
are not imported or modified. This is NOT yet a native NOVA signal comparison.
The final 180 matured signal dates use 20-session walk-forward blocks; fit on
at most 120 prior sessions, with outcomes strictly matured before block start.
All weights, preprocessing and symbol offsets are learned only on that training
prefix. Prior index data is lagged. Probability head is uncalibrated, and costs
30/50 bps per side are assumptions, not actual fills. Report aggregate market and
regime results, Brier, coverage and weights, not portfolio MDD or live performance.

No historical FX/news/financial point-in-time corpus is established; do not
impute these factors from today's headlines or fabricate a sentiment series.
Next steps only after historical readback: native matched baseline, point-in-time
FX and filing availability audit, frozen prospective protocol. Do not promote
on historical replay or enable order execution. No UI change without approval.
The new workflow is read-only, main only, single first-attempt push trigger for
the workflow file and manual dispatch; no recurring schedule. Existing audit,
collection, paper trading and signal schedules untouched. CI tests use synthetic
fixtures; they do not establish predictive performance. No new secret or grant.
