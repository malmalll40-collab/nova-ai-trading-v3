# Read-only paper strategy scorecard

Existing guarded evolution outcome audit reuses its verified archive, calendar and immutable DB receipts to compute a compact paper_league report. No new schedule, credentials, provider calls or database writes. Three strategies, 10m KRW initial capital, same fixed five-session horizon. No return/drawdown before settlement. No operational rank or strategy promotion. Report errors are isolated and sanitized. The report is workflow output only; no public dashboard or persistence is enabled. Existing activation flag is unchanged and real data verification remains pending.

## Selected-outcome regime attribution
The report adds `regime_attribution` and `regime_basis` using frozen observation-time classifications. These are selected-trade counts, realized KRW PnL, fees and conditional win rates, not separate regime portfolios or regime returns. Counts, costs and PnL must reconcile to the whole-arm ledger. Empty, pending or unavailable rounds do not contribute. The current import viewer remains aggregate-only; the additional fields are in the research artifact. No new data provider, scheduler, database write, signal authorization or live ranking is introduced.

## Regime viewer
The local scorecard viewer accepts legacy aggregate files and validates newer regime attribution against aggregate selected counts, realized PnL and fees before displaying it. All imported files remain explicitly unverified as to origin. No server upload, credential storage or operational strategy ranking.
