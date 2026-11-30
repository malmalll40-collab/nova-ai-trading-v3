# Composite ATR/PRO historical research (2026-12-01)

Research only; no live ranking, signal, order, schedule or database changes. Original KRX ZIP SHA-256 b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753, 1,995,617 rows and 729 observed dates. All 493 chart selection event OHLCV values matched the original source, 90 PRO events are a subset, and 39 repeat PRO events reproduce previous counts. Five-session outcomes known for 487/493 ATR events and 90/90 PRO events. Features available on all 493. Observed calendar, adjusted prices, point-in-time universe, and tradable execution not independently certified. Earlier extended 731-session cohort not fully reconstructed.

Three exploratory conditions (selected after previous historical research, not a preregistered independent test):
- Signal-day turnover >= median turnover of preceding 20 observed sessions.
- Mean true range over last 5 sessions / last 20 sessions <= 0.90; not Wilder ATR.
- Signal close / close 5 sessions earlier - 1 >= 0.02.
Use only data through signal day; require valid 21 consecutive observed rows and unchanged listed shares during feature window. Next observed open entry, fifth observed close exit, net = exit/entry * (1-0.006)/(1+0.006)-1. Success net >= 3% and minimum low/entry-1 > -5%; risk net <= -5% or minimum low/entry-1 <= -5% or unknown outcome. Require valid positive future OHLC and unchanged listed shares. Unknown is failure for success and -100% in stress average; known-only mean is not portfolio return. Signals overlap. All rules use identical definitions.

| Scope/rule | n | Success | Risk | Known-only mean | Stress mean |
|---|---:|---:|---:|---:|---:|
| ATR baseline | 493 | 147 | 163 | 1.007% | -0.222% |
| ATR turnover | 317 | 93 | 117 | 0.781% | -0.173% |
| ATR compression | 144 | 47 | 38 | 1.270% | 0.566% |
| ATR momentum | 302 | 90 | 99 | 1.269% | 0.599% |
| ATR all three | 42 | 18 | 9 | 2.985% | 2.985% |
| PRO baseline | 90 | 39 | 25 | 2.750% | 2.750% |
| PRO all three | 17 | 9 | 3 | 5.607% | 5.607% |
| Repeat PRO baseline | 39 | 21 | 9 | 4.570% | 4.570% |
| Repeat PRO all three | 9 | 6 | 2 | 8.215% | 8.215% |

Sensitivity: exclude all five symbols with >=4 repeat PRO signals (full-sample diagnostic, not a deployable rule). ATR baseline 110/418 successes (26.32%), mean +0.55%; composite 10/30 (33.33%), +1.41%, risk 7/30. PRO baseline 20/56 (35.71%), +1.76%; composite 2/7 (28.57%), +1.21%. Repeat PRO composite only 1 event, unsuccessful. Through 2025 ATR composite 11/27 (40.74%), +2.41%; 2026 7/15 (46.67%), +4.03%. After concentration exclusion: through 2025 6/18, +1.07%; 2026 4/12, +1.91%. The latter period is NOT an unseen holdout. ATR composite covers just 42/493 signals (8.52%) and 18/147 baseline successes (12.24%); remaining 129 successes missed. Conditional rates are not equal-capacity or full-portfolio comparisons.

Decision: HOLD. ATR composite may be observed as a pre-specified research stratum without changing existing rankings, but PRO improvement does not survive concentration exclusion. Require future independently timestamped observations, fixed thresholds, symbol/day clustering and portfolio/execution comparison before adoption. No new future collection or scheduling authorized by this report.