# Expanded ATR confirmation audit — 2026-12-01

Research only. Recomputed from original KRX ZIP SHA-256 b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753: 1,995,617 stock rows, 729 observed dates; 493 ATR selection OHLCV matches, 487 known 5-session outcomes, 90 PRO, 39 repeat PRO. Reproduced PR92 baseline 147 successes and strict composite 18/42. All added features available for 493 events. No live decisions, orders, schedule, or database changes.

Baseline three conditions: turnover / preceding 20-session median >=1; mean TR5 / mean TR20 <=0.9; close / close five sessions earlier -1 >=0.02. Strict = all three. Expanded = strict OR (at least two of the three AND confirmation). Confirmation alternatives: RSI14 in [50,70], MACD histogram increase vs preceding session, market-relative 20-session return >0, volume / preceding 20-session median >=1, or at least two of these four confirmations. RSI uses EWM alpha=1/14 seeded from first available delta (not exact SMA-seeded Wilder); MACD EMA12 minus EMA26 and EMA9 signal; both use 61 trailing bars with unchanged listed shares and complete positive OHLC. Relative return benchmark is same-market cross-sectional median of observed stocks' 20-session returns, with positive endpoint closes, unchanged endpoint shares and exactly 20 observed sessions between endpoints; NOT official KOSPI/KOSDAQ index. Features only through signal date. No tuning to outcomes within this run, but thresholds chosen following prior retrospective research.

Outcome: next observed open to fifth observed close, per-side cost 0.006; net = exit/entry*(1-.006)/(1+.006)-1. Require complete positive future OHLC and unchanged shares. Success net >=3% and worst low decline strictly less than 5%; risk net <=-5% or worst low decline >=5% or unknown. Known-only mean; stress mean imputes -100% for unknown. Overlapping signals; no portfolio performance claim.

| Rule | n | success | risk | known | mean net % | stress % |
|---|---:|---:|---:|---:|---:|---:|
| Baseline |493|147|163|487|1.0074|-0.2219|
| Strict 3 |42|18|9|42|2.9851|2.9851|
| At least 2 |276|79|99|274|0.9872|0.2554|
| Expanded RSI |233|65|83|231|0.9248|0.0585|
| Expanded MACD |209|63|70|208|1.4919|1.0063|
| Expanded relative |262|76|91|260|1.1114|0.3396|
| Expanded volume |233|68|86|231|1.0528|0.1854|
| Expanded >=2 confirmations |270|76|97|268|0.9097|0.1622|

MACD expanded captures 63/147 baseline successes vs strict 18/147. Conditional success 30.14% vs strict 42.86% and baseline 29.82%; risk 70/209 vs baseline 163/493. Exclude five full-sample symbols with >=4 repeat PRO events: baseline 110/418 success, 142 risk, mean +0.5470%, stress -0.8963%; strict 10/30, 7 risk, mean +1.4081%; MACD 46/179, 61 risk, mean +0.9725%, stress +0.4084%. MACD success rate drops to 25.70% vs baseline 26.32%. Through 2025 MACD 38/136, risk47, mean +1.0018%; 2026 MACD 25/73, risk23, mean +2.4178%; after exclusion, through2025 28/114, risk39, mean +0.6720%; 2026 18/65, risk22, mean +1.5076%, stress -0.0540%. 2026 is not unseen. No formal statistical inference, no independently certified adjusted prices, official trading calendar, point-in-time universe or execution. Exclusion is diagnostic not a tradable rule.

Decision HOLD. Strict and expanded MACD can be compared as separate research strata. Expanded MACD improves coverage and known-only mean but loses strict precision, does not lower baseline risk proportion, and does not improve success rate after concentration exclusion. Freeze definitions before independent prospective observations; compare fixed capacity/portfolio and clustered uncertainty, including all rejected signals. Do not replace existing signals or start any schedule.
