# Earliest eligible collection policy (2026-12-06)
- Prefer the first safe slot after completed-day publication eligibility; use reviewed exchange calendar and never substitute current-day partial bars.
- Existing NOVA policy: next reviewed session 08:00 KST eligibility, not independently verified publication. Stock stage 08:15, daily archive 08:35, ETF pilot 08:50. Fallback 11:35 then 20:10 only if no durable claim. GitHub scheduler may delay delivery.
- Already published backlog should not be held solely for evening hours. ETF pilot remains one request per exchange session and subject to existing authenticated job, admission mutex, load, quota, validation and storage checks. No automatic retry after claim. No catch-up activation until pilot review; no orders or strategy changes.
- The next eligible official stock/ETF session for Dec 4 is Dec 7 under this conservative policy. Earlier calendar-day release is not assumed. Do not force collection on holidays or unverified release times.
