# Private paper account activation contract (disabled by default)
- Single-owner account only; NOVA shared login is not identity.
- Server-only fixed UUID, separate owner token (32–256 chars), dedicated DSN and explicit enable flag. Never reuse the NOVA access token or DATABASE_URL.
- Dedicated database `nova_paper`, restricted `nova_paper_writer`. Provision after review, authenticate as writer, verify permissions and real readback before any activation.
- No public account registration, account IDs accepted from client, automatic simulation scheduler, broker endpoints, or credential exposure.
- Browser-local account remains unchanged. Future UI must not store the owner secret in localStorage or URL, and must explicitly distinguish local and cloud accounts. No automatic migration of existing local records.
- This PR does not provision Neon or configure any Render secret. Owner authentication and UI are required before production use.

## Read-only preflight (Phase 10)
Keep `NOVA_PAPER_CLOUD_ENABLED=0`. Configure a separately generated owner token and fixed UUID, and a password-bearing TLS DSN for the dedicated writer. Do not paste secrets into issues, chat, logs or source control. From a trusted environment with those variables and the existing shared access token, run `python -m nova_paper_cloud_preflight`. The command checks identity, append-only privileges and readable tables using a read-only transaction and prints a sanitized state only. `READ_ONLY_READY` is not permission to activate: an authenticated endpoint smoke test and explicit owner activation remain required. No production connections are reset or settings changed by this command.

## Render runtime diagnostic
On configured startup the server runs the same permission and table-read checks once in a daemon thread, reporting only `paper_runtime_preflight` state and whether enablement was requested. No secret, DSN, UUID, account data, environment mutation, provider call or database write is emitted. The CLI still requires disabled mode. Runtime `READ_ONLY_READY` is not authenticated HTTP proof. Keep disabled until actual runtime readiness is verified; a successful authenticated owner GET is separately required after enabling. No new paid service or recurring job is created.

The runtime probe is intentionally informational; it does not modify the enable flag or authenticate a browser session. A production owner GET must still demonstrate the intended account boundary.
