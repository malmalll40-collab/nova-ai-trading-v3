# December 2026 schedule recovery

The existing Free Neon function srerecovery serves two independent routes.
The original srenight monitor only reads audit metadata. All dates and times below are KST.

* /backup checks approved December sessions and a two-minute delivery window. Each trigger ID is bound separately. It checks the workflow blob on main, active runs in the last day, and same-slot deliveries. The workflow rejects independent requests older than eight minutes. The final database locks, session clocks and original claim checks still apply.
* Archive checks run at 08:03, 08:23 and 19:31. The two morning research checks run at 08:41 and 08:46. ETF runs at 11:36. Early or late GitHub events cannot create a backdated pre-open record. A scheduler race may start a second workflow, so check stored rows before drawing conclusions.
* / checks for missing ATR and evolution receipts at 22:40. A durable one-time claim precedes a read-only outcomes request. Never release a claim after ambiguous delivery.
* The separate /preflight route is for a single authenticated read-only check with night dispatch disabled. Leave this trigger disabled between checks.

Build with Node 24 and python neon_functions/sre_night/package_recovery.py /tmp/recovery.zip. The deployment needs the bundled PostgreSQL driver. Do not upload the source files alone. Run node --test tests/test_sre_neon*.cjs from the repository root after any workflow change. Review and update blob pins before a new deployment.

The repository Actions credential is scoped to this repository. Keep it and the restricted claim DSN in function secrets only. Bind NOVA_SRE_{ARCHIVE,EVENING,OBSERVE,ETF}_TRIGGER_ID to the matching schedule. The two switches are NOVA_SRE_BACKUP_ENABLED and NOVA_SRE_NIGHT_DISPATCH_ENABLED. Disable the respective triggers to pause requests immediately. No retry follows ambiguous delivery.

On Render the December ETF repair requires NOVA_ETF_ROLLING_RECOVERY_ENABLED and the existing pilot flag. The first pilot, prefix, daily hashes and counts must agree. From December 14 through 30 it can reserve at most three eligible days per session in order. Failed or ambiguous reservations require review. Once current, the same path collects only new eligible days. The ordinary continuous path is separately gated. Revisit the 2027 calendar and flags before rollover. No orders or historical signal promotion.
