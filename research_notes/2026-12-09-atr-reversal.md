# Frozen ATR reversal: exploratory-only, 2026-12-09

User idea: buy near the existing ATR stop line and sell at the original target. Actual local historical replay, no production calls, no order or signal authorization.

## Fixed research rules
- Anchor every 40th observed session, 145 valid consecutive bars minimum; ATR14 simple rolling true range, ATR/close <= 10%.
- Freeze anchor close P, ATR A, original stop S=P-2A, target T=P+3A, new stop S-A.
- Watch next ten observed sessions for first low <= S. Limit strategy assumes a fill at min(open,S); an opening below the new stop is modeled as immediate exit at that open (optimistic execution assumption, 23 resolved cases). Next-open variant buys following session only when between new stop and original target.
- Confirmation within three bars including touch requires close >= S, bullish bar, close above previous close and RSI rising. Next open only. RS variant also requires 20-day return above same-market index and volume >= preceding 20-day average. Split variant exits half at entry-target midpoint.
- Maximum 20 sessions including entry. Gap-down stop uses opening price; ambiguous intrabar stop and target resolves stop first, no same-bar target following intraday limit fill. Base 15bp per side, stress 30bp per side; assumed fills, not tick/queue/slippage certification.
- Strict raw-price continuity, observed date adjacency and unchanged shares; incomplete outcomes are separately counted. No independently verified corporate action, calendar, adjusted prices, or full market inventory.

## Observed sample
2016-11-28–2023-11-24 (1721 observed sessions, 100 per market), 2023-11-27–2026-11-25 (729 observed sessions, 100 per market). First-date deterministic SHA256 panels, possible overlap across periods. 7260 anchors, 2257 touches, 252 unresolved watch windows. Recent stock ZIP has no index, so RS and regime metrics unavailable there; historical periods were previously studied, no independent holdout. The local full archive replay and five focused tests ran successfully. Aggregate report SHA256 0f629e652ce9218031cd6d482bc20d98c74d35e8ebb5b78248296d3a228b37a3. Private archives not committed.

| Strategy | Resolved trades | Win % | Target % | Stop % | Mean net % | Stress % |
|---|---:|---:|---:|---:|---:|---:|
| Limit |2195|25.604|10.342|72.210|0.090|-0.209|
| Next open |1988|27.565|12.726|68.159|0.013|-0.287|
| Confirm |1177|38.997|21.325|51.317|0.392|0.091|
| Confirm RS (7-year only) |123|43.902|37.398|46.341|-0.881|-1.178|
| Confirm split |1177|43.500|21.325|51.317|0.255|-0.045|

Anchor-day regime determined by prior 20-session index return (>3%, <-3%, otherwise sideways). Historical down-market confirm: 190 resolved trades, 50% wins, mean 1.848%, stress 1.543%, worst -26.162%; 1 unknown exit and 1 unknown entry; sideways confirm stress -0.280%; rising confirm stress -0.872%. Overall confirm unknown exits 46, worst -29.539%; assuming -100% for unknown exits as an illustrative bound yields -3.384%. Recent confirm: KOSPI 199 resolved, stress -0.259%; KOSDAQ 149, stress 1.489%. No candidate merits promotion based on this evidence. Need disjoint and prospective comparisons, sensitivity, full signal parity (5-Core/PPS not implemented), index restoration, and gap/liquidity execution checks. Keep current engine, collectors and morning pilot unchanged.
