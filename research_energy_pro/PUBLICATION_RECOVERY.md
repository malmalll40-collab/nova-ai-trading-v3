# KRX publication recovery — 2026-12-01

Scope: historical staging only. GitHub Actions run 46530094760 reported PublicationPending for 2026-11-30; original claim remains intact. No signals, orders, scheduling or threshold changes.

Before manual execution, a DBA must review and provision this dedicated ledger in the nova_research database (not the operational neondb). Do not drop, delete or reset collection_attempt. Do not provision in production until reviewed and tested.

```sql
CREATE TABLE nova_volume_stage.publication_recovery (
    day date NOT NULL REFERENCES nova_volume_stage.collection_attempt(day),
    attempt_no integer NOT NULL CHECK (attempt_no BETWEEN 1 AND 2),
    source_run text NOT NULL CHECK (source_run = '46530094760'),
    state text NOT NULL CHECK (state IN ('CLAIMED','PUBLICATION_PENDING','UNCERTAIN','COMMITTED')),
    claimed_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    PRIMARY KEY(day, attempt_no),
    CHECK (day = DATE '2026-11-30'),
    CHECK ((state = 'CLAIMED') = (finished_at IS NULL))
);
GRANT SELECT, INSERT ON nova_volume_stage.publication_recovery TO nova_volume_collector;
GRANT UPDATE (state,finished_at) ON nova_volume_stage.publication_recovery TO nova_volume_collector;
```

The script accepts only the reviewed date and run, verifies the original durable claim and dedicated restricted TLS identity, and uses a shared transaction lock. A new durable claim precedes provider I/O. Only a classified empty publication permits a second manually triggered attempt, after at least two hours. Unknown errors or interruption block further requests. Snapshot rows and the successful ledger state commit atomically; a separate readback verifies the existing canonical digest. Independent inventory verification remains false.

Run synthetic policy checks: python -m research_energy_pro.publication_recovery --self-test

Runtime requires the pinned research_v30 package at 2894c7ae05637ba8febe3a1befda94a6b0de313c, psycopg, existing restricted environment secrets and the ledger. Manual invocation with explicit --day 2026-11-30 --source-run 46530094760. No automated schedule. Do not rerun on uncertain status. The 2026-11-30 data remains indicator-only under the frozen research protocol.

Limitations: no authenticated calendar or independent inventory proof; synthetic policy checks alone are not a live PostgreSQL integration test. Actual provider availability and recovery result must be verified separately.
