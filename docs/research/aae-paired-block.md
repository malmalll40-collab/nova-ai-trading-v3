# Paired block review (research only)

The existing AAE ledger provides summary metrics, not the paired session paths necessary to estimate comparative uncertainty. Do not infer a confidence interval from those aggregates. Given the original selected-walk JSON (`rows`, `days`), run:

`python nova_aae_paired_block.py --input selected-walk-input.json --out paired-block-report.json`

The script compares static lanes with ATR on identical market days, preserving four opportunity slots per trading day (two per market). Missing outcomes are penalized at -100% as in the existing selected-walk score; intentional abstention contributes zero. It resamples consecutive trading-day blocks of 10 and 20 days, using 1,000 deterministic draws per block length. This is an exploratory percentile interval, not a formal independently verified hypothesis test. No multiple-comparison adjustment. Repeated review of the same historical period cannot produce independent future evidence.

This change does not rewrite the frozen selected-walk report, review ledger, live thresholds or signal selection. Real paired results require the original matched session-level input; synthetic tests are not empirical trading evidence.
