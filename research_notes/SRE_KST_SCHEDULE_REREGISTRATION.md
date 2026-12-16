# GitHub schedule re-registration pilot — 2026-12-16

Convert only the SRE evening fallback schedule to the GitHub-supported timezone
field. 13:15 UTC weekdays and 22:15 Asia/Seoul weekdays are equivalent. Change
the exact event.schedule comparison with the cron. Keep the existing 22:15–23:45
runtime/official calendar guard, job concurrency, permissions and receipt checks.
No workflow file deletion, history deletion, database change or secret change.

Reference: https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onschedule
GitHub notes schedule delays and possible dropped jobs under load. An early-looking
same-day run might be a late prior occurrence; nominal occurrence date is not
available from the run metadata. Re-registration is an experiment, not a guarantee
of provider-side repair. Record created_at, run_started_at, runtime KST and verified
receipt; compare actual deliveries over several reviewed sessions.

Primary ATR/evolution workflow bytes must stay pinned until a separate coordinated
receiver/recovery package update. This pilot changes only the unpinned fallback
workflow. Independent Neon primary clock deployed version 11, configured and
enabled at 21:11 and 21:26 KST, existing 22:40 recovery and monitor still active.
Actual independent primary audit execution has not yet been verified. December
calendar only; no January authorization. Keep all time and duplicate guards.
