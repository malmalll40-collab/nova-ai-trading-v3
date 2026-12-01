# Overnight historical collection

Manual window is 20:00 inclusive to 08:00 exclusive Asia/Seoul. Before midnight the target is today; after midnight it is yesterday. Only configured reviewed dates after 2026-11-25 are eligible. No collection on an unlisted session or outside the window. Current configured calendar ends 2026-12-30 and is not independently authenticated.

No schedule is added. The existing signal draft window and frozen research rules are unchanged. No trade or prospective activation.

Before runtime, DBA provisions the following additive ledger only in nova_research, after tests pass:

```sql
CREATE TABLE nova_volume_stage.window_attempt (
    day date NOT NULL REFERENCES nova_volume_stage.collection_attempt(day),
    attempt_no integer NOT NULL CHECK (attempt_no BETWEEN 1 AND 2),
    state text NOT NULL CHECK (state IN ('CLAIMED','PUBLICATION_PENDING','UNCERTAIN','COMMITTED')),
    claimed_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    PRIMARY KEY(day,attempt_no),
    CHECK ((state='CLAIMED')=(finished_at IS NULL))
);
GRANT SELECT ON nova_volume_stage.window_attempt TO nova_volume_collector;
GRANT INSERT(day,attempt_no,state) ON nova_volume_stage.window_attempt TO nova_volume_collector;
GRANT UPDATE(state,finished_at) ON nova_volume_stage.window_attempt TO nova_volume_collector;
```

Manual collect retains original durable claims. New attempts are recorded before provider IO. At most two attempts per day; only a positively classified empty successful response permits a second manual attempt, after at least two hours and within the same collection window. Unknown failure/interruption stops retries. Existing snapshots are read back without new provider calls. Legacy claims lacking a snapshot and new ledger require review; do not reset old claims. Data is committed with the ledger state and read back. Independent stock inventory is still unverified.
