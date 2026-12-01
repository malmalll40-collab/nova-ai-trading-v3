-- Reviewed one-off historical input recovery. Apply only to dedicated nova_research.
-- Not a formal receipt. No change to original attempt ledger.
BEGIN;
CREATE TABLE nova_volume_stage.late_history_recovery (
  day date PRIMARY KEY REFERENCES nova_volume_stage.collection_attempt(day) CHECK(day=DATE '2026-12-01'),
  source_run text NOT NULL CHECK(source_run='46656760517'),
  state text NOT NULL CHECK(state IN ('CLAIMED','PUBLICATION_PENDING','UNCERTAIN','COMMITTED')),
  claimed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  finished_at timestamptz,
  CHECK ((state='CLAIMED')=(finished_at IS NULL))
);
REVOKE ALL ON nova_volume_stage.late_history_recovery FROM PUBLIC;
GRANT SELECT, INSERT(day,source_run,state), UPDATE(state,finished_at) ON nova_volume_stage.late_history_recovery TO nova_volume_collector;
COMMIT;
