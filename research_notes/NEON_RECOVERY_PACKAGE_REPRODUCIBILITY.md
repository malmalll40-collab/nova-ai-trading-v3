# Reproducible recovery package
Build-only workflow, no secrets, deploy calls, database access or scheduled operations.
Uses the existing locked dependency and package script, validates both Node watchdog
test suites, exact zip members, CRC, bounded size and SHA256. The binary artifact is
retained seven days; only the named repository-owned bootstrap PR emits a bounded
public-code package handoff. Never include environment data or credentials.
Deployment remains a separately verified action: compare package bytes/hash, verify
the existing receiver pins and active function config, preserve existing secret
values and 22:40 schedule, stage new audit trigger disabled, then verify before
enabling. GitHub's own schedule re-registration is a separate experiment, not
proof of corrected service-side delivery. Do not edit pinned receiver workflows
without coordinated review and updated independent deployment.
