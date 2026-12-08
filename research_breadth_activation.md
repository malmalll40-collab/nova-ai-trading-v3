# NOVA forward research activation checklist

No activation until the historical rehearsal succeeds. The writer role/table are
already provisioned in nova_research; no writer password has been configured.

1. In the Neon console, set a strong unique password for **only**
   nova_breadth_writer. Do not reset an existing collector or owner password.
   Do not paste any DSN/password into issues, commits, or chats.
2. Copy the TLS connection string for nova_breadth_writer, database
   nova_research. Do not use an owner/admin connection string.
3. In GitHub Settings → Environments → nova-collection, add the environment
   secret NOVA_BREADTH_WRITER_DSN. Retain the existing
   NOVA_VOLUME_RESEARCH_DSN. Do not change other environment settings.
4. In Actions → NOVA breadth forward observation, manually run **preflight**
   on main. Require ACTIVATION_PREFLIGHT_OK. This works before activation and
   never writes the DB or requests provider data.
5. Only after successful preflight and historical rehearsal, add repository
   Actions variable NOVA_BREADTH_FORWARD_ENABLED = 1. Leave missing or 0 to
   disable. Schedule is 08:35 and 20:20 KST on weekdays; actual reviewed
   sessions, publication times and pre-open deadlines are enforced.
6. Verify the first real pre-open workflow log and committed evidence row.
   No retrospective observations or retries after opening. Missed sessions
   remain missing. No automatic live strategy promotion.

The scheduled workflow is research only. No orders, provider calls, or changes
to existing production scoring. A preflight pass does not prove prospective
performance or actual scheduled observation reliability.
