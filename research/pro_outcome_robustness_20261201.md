# PRO outcome robustness audit (2026-12-01)

Research only; no live signal, order, or schedule changes. Input: original KRX ZIP, SHA-256 b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753, matching archive manifest. Read 1,995,617 stock rows across 729 observed stock dates. The earlier larger 2,001,160-row / 731-session research population is not claimed to have been fully reconstructed. 90 unique Neon PRO date/symbol pairs were evaluated, all with five subsequent observed stock dates available and unchanged shares outstanding during outcome window. Observed dates are not independently certified exchange calendar dates. Unadjusted prices; corporate actions and executable liquidity not independently verified.

Definition: repeat = prior same-symbol PRO within 5 observed trading sessions. Entry next open; exit fifth close; net = exit/entry*(1-0.006)/(1+0.006)-1. Success = net >= 3% and minimum low/entry-1 > -5%; risk = net <= -5% or minimum low/entry-1 <= -5%. All known outcomes. Overlapping events, not portfolio performance.

| Cohort | n | Success count | Success rate | Mean net return | Risk count |
|---|---:|---:|---:|---:|---:|
| First (not repeated) | 51 | 18 | 35.29% | 1.36% | 16 |
| Repeat | 39 | 21 | 53.85% | 4.57% | 9 |
| First excluding all symbols with >=4 repeat events | 39 | 14 | 35.90% | 1.78% | 10 |
| Repeat excluding all symbols with >=4 repeat events | 17 | 6 | 35.29% | 1.71% | 5 |

Exclude all five concentrated symbols rather than arbitrarily break ties. This exclusion uses observed full-sample counts and is a diagnostic, not a deployable signal rule. Equal-weight symbol success rates: first 35.11%, repeat 47.22%. Among 18 symbols with both groups, mean within-symbol success difference +4.44 percentage points, mean within-symbol return difference +1.32 points; only six symbols have strictly higher repeat success. 2026 repeat cohort only five events (four successes), first cohort ten events (six successes). No statistically independent future proof.

Repeat success vs non-success median features (signal date available only):
- Volume / preceding 20-session median: 0.955 vs 0.873.
- Turnover / preceding 20-session median: 1.003 vs 0.906.
- Mean TR5 / mean TR20: 0.867 vs 0.881.
- Close / EMA20 - 1: 5.65% vs 4.76%.
- Close / EMA50 - 1: 9.66% vs 9.83%.
- Prior 5-session close return: 2.50% vs 1.56%.
- Prior 20-session close return: 16.48% vs 17.45%.

EMA uses 61 available bars; true range uses previous close (not Wilder ATR). These descriptive differences are exploratory, not validated thresholds. No RSI/MACD or relative-strength result claimed here. Small sample and repeated use of historical data prevent reliable feature selection.

Decision: HOLD; no automatic repeat-PRO bonus. Next: freeze prospective comparisons (same date, liquidity, volatility, market regime, symbol clusters; no tuning after outcomes); distinguish candidate counts and actual execution; require independent observation with mature outcomes. Private signal-level data not published.
