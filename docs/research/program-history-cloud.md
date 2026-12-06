# Program history cloud batch

Research-only, disabled by default. No web route, start hook, order operation, account query, new service, or scheduler. A deployment does not activate it.

Prerequisites: provider-approved private derived-summary storage, registered and suitably restricted egress IP, quota confirmation, existing Neon history_window_evidence table, and credentials installed securely outside Git. Do not register shared regional IP ranges indiscriminately. Use a restricted database role for future scheduled execution.

Environment: KIWOOM_APP_KEY, KIWOOM_APP_SECRET, DATABASE_URL; NOVA_PROGRAM_CLOUD_ENABLED=1, NOVA_PROGRAM_PRIVATE_SUMMARY_GRANT=1, NOVA_PROGRAM_EGRESS_AUTHORIZED=1 only after verification. Never commit credentials. Rotate any keys exposed in chat or files.

Manual first authorized cloud probe: python -m nova_program_history_cloud --execute --limit 1. Maximum 33 requests per batch, one token issuance, 3 seconds between calls. On rejection stop; do not retry automatically. PostgreSQL advisory lock prevents parallel batches of this module. Each successful summary commits independently. Existing summaries count as coverage evidence, not recoverable raw responses. Historical availability and market scope remain unverified. No raw provider data is transferred or stored. Separate authorization and validation are needed for daily-feature research and automatic scheduling. The fixed date window is not a full exchange calendar attestation.
