---
date: 2026-12-17
type: added
impact: high
title: Connect an AI assistant that acts as you, read only, once an administrator allows it
area: Account access
link: accounts:access
pr: 236
---
An administrator can sign **Assistant access** settings that name the roles and AI assistants allowed; it is off at the start. A person then approves an allowed assistant after signing in as usual, sees it under **Account access** and can end it there. Each call is checked against the account at that moment, nothing is changed or signed through an assistant, and admin, quality and auditor review every call and refusal under **Assistant calls**. Its first tool only names whom the assistant acts for.

## Technical notes

- New app `assistants` with migrations `0001_initial` and `0002_call_record_guard` (append-only trigger on the record of calls, reusing `oq_immutable`). One open connection per person and assistant (partial unique constraint); a new approval replaces it.
- MCP endpoint `POST /assistant/mcp`, protocol revision 2026-07-28 only (stateless; `server/discover`, `tools/list`, `tools/call who_am_i`). Earlier, handshake-based clients get `UnsupportedProtocolVersionError` (-32022) with the supported version.
- OAuth 2.1 authorization server built on the existing `authlib` dependency: `/assistant/authorize`, `/assistant/token`, `/.well-known/oauth-authorization-server` and `/.well-known/oauth-protected-resource[/assistant/mcp]`. Authorization code with PKCE S256 and the RFC 8707 resource, RFC 9207 `iss`, public clients listed by an administrator only (no dynamic registration, no client ID metadata documents), access tokens of 15 minutes and single-use refresh tokens of 8 hours that never reach beyond 30 days after approval, stored as SHA-256 digests. A listed http loopback redirect accepts any port (RFC 8252 section 7.3).
- Every server address answers 404 while access is off. Serve it over HTTPS (OAuth refuses plain HTTP except to localhost); the canonical address comes from the request host behind `SECURE_PROXY_SSL_HEADER`.
- Audit actions `signed.assistant_access_authorized`, `assistant.connection_approved`, `assistant.connection_ended` and `assistant.connection_revoked` (ended automatically when a used code or refresh token returns).
- The `authlib` logger is capped at WARNING so that a debug log level never prints issued tokens.
