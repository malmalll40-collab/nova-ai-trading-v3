# NOVA sector and program research pilot V1

Research-only. Not activated in the web server, recommendations, signal search, storage or scheduled jobs.

## Source contracts
- KIS official examples: `examples_llm/domestic_stock/inquire_daily_indexchartprice/` (FHKUP03500100; U, sector code, date range, D; output1 identity and output2 OHLC).
- KIS official examples: `examples_llm/domestic_stock/program_trade_by_stock_daily/` (FHPPG04650201; J, six-digit code, date; output daily gross buy/sell and net share quantity).
- https://github.com/koreainvestment/open-trading-api
- No Naver Finance scraping. Index codes must be checked against the official master. Current stock-sector membership is not proof of historical membership.

## Scope
One explicitly requested symbol and reviewed sector; two index requests (sector and broad market) and one program request. No continuation/pagination, no automatic retry beyond existing KIS client. Strict 21 index sessions and 5 program sessions. Exact date/market/identity validation and share accounting. Missing data remains unavailable. No currency amount or whole-market volume ratio until units and session scope are confirmed. KRX next-session publication eligibility is a conservative pilot restriction, not proof of KIS availability.

Run locally only when existing KIS credentials are securely configured:
`python -m nova_sector_program_pilot --symbol <code.KS> --market KOSPI --sector-code <reviewed-code> --asof YYYY-MM-DD --execute`

## Next steps
1. Verify actual API entitlements, response identity, units and coverage on a bounded sample. Do not print credentials or raw provider errors.
2. Independently review sector master and historical membership; store observations with actual availability timestamps, immutable hashes and verified date/market identities. No bulk collection yet.
3. Freeze baseline, sector-only, program-only and combined alternatives before observing future results. Compare next-open 5-session net returns, adverse movement, coverage and equal-slot opportunity cost, with time-ordered holdout and block intervals; never tune repeatedly on the same holdout. Existing signals remain unchanged until independent prospective verification. No score or expected accuracy claimed.

## Observation contract V1
For one manually authorized local pilot, add `--output ./new-observation.json`. The file contains only normalized index closes and program share counts, exact session dates, computed features, capture start/end times and SHA-256. Exclusive creation refuses overwriting. The end timestamp is actual observation completion, not the data's claimed original publication time. Hashes are integrity evidence, not provider signatures. Recompute all features and recheck the reviewed calendar before reuse. No account-wide quota proof has been established; do not install a production route or automated collection by bypassing the existing research transport gate.

Freeze exploratory subset filters before any real outcomes: sector excess returns positive at 5 and 20 sessions; program latest and 5-session cumulative net shares positive and at least 3 positive sessions. Combined is intersection. No refill. Reject records observed after the decision timestamp. Membership remains unverified, and flags never authorize promotion. Independent future data, membership history, source scope and opportunity-cost evaluation remain prerequisites.

## Transport admission V1
The earlier direct CLI execution path is disabled until a trusted live coordinator is installed. A separate, offline-tested adapter accepts only the exact three planned requests in order, uses the existing shared reservation and independently supplied quota evidence, rechecks scope/time before dispatch, spaces requests at least 2.1 seconds apart, and stops on the first failure. It does not expand the general history allowlist. No server route, runtime coordinator, credentials, quota policy changes, scheduled job or production collection is enabled. A local policy permit is not independent account quota evidence. Existing unknown reservations must not be forcibly released.

## Alternative existing KRX source audit
The daily archive collector preserves full KOSPI/KOSDAQ index responses, although the manifest exposes only broad index closes. Audit the six existing private MAX stock-input bundles (2026-11-26 to 2026-12-03), using the existing read-only role and environment. Validate bundle and all four response hashes, exact session, index class/name uniqueness and broad closes; report only aggregate identity coverage. No provider requests, new DB permissions, data writes, or output of raw rows. A six-day index inventory does not prove historical constituent membership, twenty-day features or program flow. The KRX Open API service list provides KOSPI/KOSDAQ series, but program trading is not confirmed as an available free endpoint; data distribution products are distinct. See https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd .

## Selective index quarantine
The first real audit rejected all six sessions at the close-value check; source and MAX copies matched byte-for-byte. Retain strict archive/response hash, session, identity uniqueness and broad index verification. For a non-broad index only, quarantine an unreported, nonpositive, nonfinite, nonnumeric or otherwise invalid close; count reasons and exclude it from complete history. An invalid broad market close or duplicate identity still rejects the entire session. The state AUDIT_COMPLETE_WITH_QUARANTINE means the inventory scan finished with unusable rows, not that the data set is complete or any strategy is eligible. No missing price is imputed; no live signals or stored source data change.

## Six-session index strength pilot
Actual archive audit 47688373246 verified 53 KOSPI-series and 39 KOSDAQ-series identities across six dates (552 valid observations). Two other index identities have 12 NOT_REPORTED observations and remain quarantined. This does not establish that all 92 indices are sector indices. Calculate one-session and five-session excess returns versus each market's verified broad index for the 90 complete nonbenchmark index identities; emit aggregate outperform/underperform/tie counts and median excess only. Exclude any identity with missing/quarantined sessions. Do not infer stock membership, twenty-session returns, historical availability, trading signal eligibility or program flow from this panel. No new provider requests or database writes.

## Rolling research dashboard
Manual authenticated read-only query of existing daily archive, bounded to the latest 21 eligible sessions since 2026-11-26. No duplication of raw data and no additional provider calls. Each source bundle is hash-verified with the same quarantine rules. The latest contiguous suffix must end at the latest eligible session; missing/rejected sessions are never bridged or silently replaced with stale results. Report aggregate 1/5/20-session index strength only when sufficient history is present, otherwise explicitly unavailable. Existing scheduled archive collection supplies new inputs without a new collection schedule. Program data and stock membership remain blocked/unverified. The UI does not trigger collection or affect recommendations.

## Alternate program data intake (offline review only)
Kiwoom's official API catalog lists ka90013 (stock daily program-trading trend), ka10010 (industry program), and ka10101 (industry code list); https://openapi.kiwoom.com/m/guide/apiguide . KRX Data Marketplace lists program trading and industry classifications; https://data.krx.co.kr/ . Native response schema, individual account entitlement, original units and data reuse rights must be verified before automatic provider integration. NOVA currently has no configured Kiwoom credentials or live Kiwoom transport. Do not request secret keys in chat.

For a user-authorized source export, retain the original file and its SHA-256. After manually reviewing the provider's field mapping, prepare a normalized UTF-8 CSV with exact header `day,symbol,market,exchange,unit,buy_shares,sell_shares,net_shares`. One symbol, five consecutive reviewed sessions, KRX-only exchange scope and share counts (not amounts, not thousands of shares unless independently converted). Example command: `python -m nova_program_file_intake --file normalized.csv --source KIWOOM --original-sha256 <original-digest> --authorized-private-export`. This is an offline validation utility, not a native provider import or verified live receipt. Source and unit claims remain explicitly unverified, actual observation timestamp is captured at review, and no database or live signal is changed. Do not use as a historical decision receipt or proof of original publication.
