# Private paper account activation contract (disabled by default)
- Single-owner account only; NOVA shared login is not identity.
- Server-only fixed UUID, separate owner token (32–256 chars), dedicated DSN and explicit enable flag. Never reuse the NOVA access token or DATABASE_URL.
- Dedicated database `nova_paper`, restricted `nova_paper_writer`. Provision after review, authenticate as writer, verify permissions and real readback before any activation.
- No public account registration, account IDs accepted from client, automatic simulation scheduler, broker endpoints, or credential exposure.
- Browser-local account remains unchanged. Future UI must not store the owner secret in localStorage or URL, and must explicitly distinguish local and cloud accounts. No automatic migration of existing local records.
- This PR does not provision Neon or configure any Render secret. Owner authentication and UI are required before production use.
