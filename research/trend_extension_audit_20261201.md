# Trend extension / chase filter audit (2026-12-01)

Research only. Independently reran original KRX ZIP (SHA256 b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753), 1,995,617 stock rows, 729 observed dates, 493 ATR selection OHLCV matches, 487 known five-session outcomes, 147 successes. Strict 42 and MACD-expanded 209 selections reproduced. PRO 90, repeat 39. All 493 had valid extension features. Historical exploratory boundaries, not independently validated actual trend-start labels.

On signal date calculate 20-session close return and close/EMA20 minus 1 (EMA seeded with first close in 61 trailing contiguous sessions with positive OHLC and unchanged shares). High extension = return >=20% OR EMA gap >=10%; low extension = return <10% AND EMA gap <5%; middle = otherwise. Boundaries were fixed for this run, not tuned to the results. No future bars used for features. Low extension does not prove that a rally has begun. Strict and MACD-expanded are as in PR92/93. Next observed open to fifth close, per-side cost .006; success net >=3% and worst low decline <5%; risk net <=-5%, worst low decline >=5%, or unknown. Known mean excludes missing, stress mean imputes -100%. No claim about actual executions, adjusted prices, official calendar, portfolio returns or independent holdout.

| Strategy/group | n | success | risk | known | mean net % | stress % |
|---|---:|---:|---:|---:|---:|---:|
| ATR baseline |493|147|163|487|1.0074|-0.2219|
| ATR low |158|36|52|156|-0.6184|-1.8764|
| ATR middle |264|90|89|260|1.9008|0.3568|
| ATR high |71|21|22|71|1.3084|1.3084|
| ATR exclude high |422|126|141|416|0.9561|-0.4793|
| Strict baseline |42|18|9|42|2.9851|2.9851|
| Strict low |14|4|3|14|0.5023|0.5023|
| Strict middle |23|12|5|23|4.7476|4.7476|
| Strict high |5|2|1|5|1.8294|1.8294|
| Strict exclude high |37|16|8|37|3.1413|3.1413|
| MACD expanded baseline |209|63|70|208|1.4919|1.0063|
| MACD low |68|13|18|68|-0.1515|-0.1515|
| MACD middle |123|45|47|122|2.2820|1.4505|
| MACD high |18|5|5|18|2.3453|2.3453|
| MACD exclude high |191|58|65|190|1.4111|0.8802|

Concentration sensitivity: exclude five symbols with >=4 repeated PRO events, a full-sample diagnostic only. ATR baseline 110/418, mean +0.5470%, stress -0.8963%; exclude high 95/365, mean +0.4386%, stress -1.2125%. Strict middle 5/15, +1.1384% vs strict baseline 10/30, +1.4081%; strict exclude high 9/28, +1.2002%. MACD baseline 46/179, +0.9725%; exclude high 43/166, +0.8688%. No consistent improvement. High extension exclusion discards 21 baseline successes, while middle-only would discard 57. Middle strict sample 23 (only 15 after concentration exclusion). Do not replace or block live signals on this evidence.

Decision: HOLD. Stop threshold proliferation. Freeze baseline/strict/expanded definitions and extension strata for independent forward observation. Compare outcome maturation, signal capture, loss exposure and symbol/day clustering, equal-capacity portfolio comparison; no new scheduler, trading, DB writes or live strategy changes authorized here. Historical analysis cannot establish future accuracy.
