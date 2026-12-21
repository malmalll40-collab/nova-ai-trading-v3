# Frozen long-model cloud capture and receipt review

Scope: research only, HOLD; no production signal, portfolio, provider call or
database write. This is an isolated capture and independent per-receipt review
lane. It does not compute performance or approve adoption.

## Private seed and source

- Free Neon project proud-flower-29331763, branch br-shy-unit-bihdm156,
  private nova-long-research bucket, fixed object NOVA_long_frozen_seed_v1.zip.
- Exact 14,976,504 bytes, SHA-256 pinned in nova_long_frozen_seed.py.
  Verified 2026-12-22 KST by re-downloading and comparing the bytes to the
  original and by executing the repository's actual seed loader. The original
feature builder reproduced 287,786 eligible rows (145,488 KOSPI, 142,298
KOSDAQ); this is feature-count parity, not full performance parity.
- Existing KRX archive via nova_atr_source_reader, with enforced read-only
  snapshot and complete chronological prefix. Missing dates block capture.
- The registered first decision remains 2026-12-21, entry 2026-12-22.
  At 08:37 KST on 2026-12-22 the source stopped at 2026-12-18.
  The first receipt was not available at that check. If the capture window
  expires without a valid independent artifact, the study is incomplete.
  Never backfill or move the anchor to conceal a missed decision.

## Workflow and configuration

The workflow is disabled by default. On the protected main branch only:
08:26 KST scheduled capture (actual clock must be 08:00–08:54 and at least two
minutes before the calendar opening); 09:18 KST separate scheduled artifact
review. The original 60 decision sessions are preserved. A manual dispatch may
only run preflight or review, and cannot create a prospective receipt. Manual
preflight is available with the capture flag off.
XKRX and the reviewed historical closure exceptions are used fail-closed;
independent official-calendar certification is still outstanding.

Environment nova-atr-research:
- NOVA_LONG_FROZEN_REVIEWED_SHA (variable): immutable reviewed commit containing
  the workflow and runner; checkout and the event workflow must match.
- NOVA_LONG_FROZEN_STORAGE_ID and NOVA_LONG_FROZEN_STORAGE_SECRET (secrets):
  dedicated free-project branch credential scoped to storage:read only.
  Do not use a branch-owner token, public access or a reusable presigned URL.
- NOVA_LONG_FROZEN_KEY (secret): dedicated random 32-byte hex HMAC key.
- NOVA_ATR_SOURCE_READ_DSN: existing authorized source reader.
- NOVA_LONG_FROZEN_ENABLED (variable): default off. Do not set to 1 until
  configuration, actual cloud preflight, and durable receipt preservation
  have been separately reviewed.

Only HMAC commitment, bounded market counts and provenance identifiers are
exported to GitHub. Reviewer checks original run and artifact origin, exact
archive SHA, real preopen artifact creation timestamp, immutable checkout, and
reconstructs the HMAC from the authenticated historical source cutoff.
An absent or duplicate capture fails; an abstention is a valid committed
decision, whereas a missing receipt is not. No credential or symbol appears
in artifacts or error logs.

## Outstanding before a complete study

GitHub artifact retention is 90 days. The frozen 60-session cohort plus five
maturity sessions can exceed that period. A durable append-only receipt archive
and a complete cohort inventory/evaluation runner are still required before
operational activation. This change intentionally does not configure
credentials, change flags, write to the DB, or enable orders/signals.
No performance claims are made from this lane.
