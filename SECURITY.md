# Security

## What is exposed

| Component | Listens on | Authentication | Notes |
|---|---|---|---|
| MCP server (`mcp_server/server_fastmcp.py`) | nothing: stdio only | none needed | started by your MCP client as a child process |
| FalkorDB | `127.0.0.1:6380` (compose) | one shared password (`FALKORDB_PASSWORD`) | no TLS. Anyone with the password can read and change the whole graph |
| Visualization UI and API (full stack only) | `127.0.0.1:8086` (compose) | none | read-only graph queries; see below |
| PostgreSQL (full stack only) | `127.0.0.1:5432` (compose) | `POSTGRES_PASSWORD` | not used by the MCP server |

The compose file binds every published port to `127.0.0.1`. If you change that to `0.0.0.0`,
anyone on your network can reach the visualization API without a password and can try
passwords against FalkorDB. Use an SSH tunnel instead (see [INSTALL.md](INSTALL.md)).

## What the code enforces

- **Visualization API:** it sends no CORS headers, so other web pages open in your browser
  cannot read the graph through it. It answers only requests whose `Host` header is
  `localhost` or `127.0.0.1` (HTTP 400 otherwise), which blocks DNS-rebinding attacks; set
  `VISUALIZATION_ALLOWED_HOSTS` (comma-separated) to allow other names. It has no login: any
  program on the machine can read the graph through it while it runs. Its request
  endpoints use FalkorDB's read-only query command; at startup the service also creates
  indexes and sets server query limits (timeout, result size, query memory).
- **Writes through the MCP tools** pass the ingestion guards (README, "Ingestion Guards"):
  blocklisted names are rejected, and `add_decision` strips or rejects tool-call markup that a
  client leaked into `rationale` instead of storing it.
- **FalkorDB:** `FLUSHALL` and `FLUSHDB` are renamed in the compose file so they cannot be
  called by accident. This is a guard against mistakes, not against an attacker who has the
  password.
- Secrets are read from the environment or `docker/.env`, which is git-ignored. The repository
  ships no credentials.

## Reporting a vulnerability

Please report security problems privately through GitHub:
https://github.com/Platano78/faulkner-db/security/advisories/new

Do not open a public issue for them. Include what you found, how to reproduce it and which
version (`CHANGELOG.md`) you ran.
