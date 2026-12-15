# DB performance and integrity baseline — 2026-12-16 KST

Actual operator-approved Neon extension activation: pg_stat_statements 1.12 on neondb and nova_research; module preloaded, query ID auto, no restart or reset. Initial live counter readback 22 entries/47 calls and 24 entries/67 calls respectively. These are mostly diagnostic queries, not a representative market-hours baseline. No index, role or connection change is justified by these initial numbers. Official guidance via Context7: https://neon.com/docs/extensions/pg_stat_statements and https://www.postgresql.org/docs/current/pgstatstatements.html.

Owner-only read-only baseline query, separately in each DB:
```sql
SELECT queryid, calls, round(total_exec_time::numeric,2) AS total_ms,
       round(mean_exec_time::numeric,2) AS mean_ms,
       round(max_exec_time::numeric,2) AS max_ms, rows,
       shared_blks_hit, shared_blks_read
FROM pg_stat_statements
WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
ORDER BY total_exec_time DESC LIMIT 20;
```
Do not reset statistics, log raw query text, add monitoring privileges, or tune queries from sparse diagnostic samples. Compare counter deltas and representative market-hours p95 request metrics, then test proposed indexes on a disposable branch before approval. Existing stock primary key (day,code) already used; 5391 index scans vs 77 sequential scans at inspection, no evidence for blindly adding indexes.

Actual structural stage checks: 13 snapshots 2026-11-26 to 12-14; 36,024 stocks, 26 index rows, no daily duplicates or unknown market, no orphan stock/index rows, no non-object payloads. All inventory_verified=false; counts are not independent inventory verification. New bounded digest audit reuses research_v30.volume_daily_stage.verify for up to 30 completed snapshots, maximum 5000 stocks per day and 32 MiB aggregate payload. Uses existing collector identity, repeatable-read read-only transaction, no KRX requests, writes, new permissions, schedules or UI. Only latest bounded days; not the 7–10-year archive. Existing immutable archive and prospective evidence protocols unchanged. The current frozen verifier intentionally rejects inventory_verified=true; report unsupported rather than relaxing. Existing DB audit workflow runs this check on relevant main changes or explicit manual invocation; no startup workload.
