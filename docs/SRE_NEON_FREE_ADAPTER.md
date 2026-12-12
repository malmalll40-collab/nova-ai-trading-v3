# Neon Functions adapter: read-only trial, not deployed

Billing gate: the currently connected NOVA organization reports Launch, not Free.
Do not deploy this function or create triggers there if zero added cost is required.
Do not downgrade or alter the production organization. A separate Free organization,
confirmed via the organization API, is required for a zero-cost Functions trial.
Official pricing: https://neon.com/pricing
Function trigger docs: https://neon.com/docs/compute/functions/triggers/schedule

The adapter in neon_functions/sre_night/index.mjs uses the documented Node 24
fetch handler and Neon-provided trigger invocation header. It accepts only a
POST to / for the 22:40 KST scheduled occurrence, on the remaining reviewed
December 2026 cohort, with an actual time before 23:20 KST. No 2027 coverage.
No database connection (including injected DATABASE_URL), claim, write,
dispatch, provider call, or order is possible in this version.

Deploy only after confirming the free organization and source archive format.
Start with NOVA_SRE_NEON_READ_ENABLED=0, then register a dedicated read-only
GitHub Actions token as NOVA_SRE_NIGHT_READ_TOKEN in the write-only secrets
interface. Trigger cron 40 13 * * 1-5 UTC, path /, disabled initially.
Verify actual deployment, scheduler invocation, logs and metadata against
existing runs before enabling the read-only flag. Receipt metadata is not
an audit performance result. The current Python watchdog and restricted
Neon claim table remain unchanged; a full Node recovery port, permission
verification, receiver integration, real authentication and duplicate
delivery testing are separately required before any dispatch. Never embed
secrets or reuse owner credentials. No existing production schedule changes.
