# Design: Remote MCP Server in Docker behind Caddy

**Date:** 2026-07-16
**Status:** Approved

## Goal

Run the Cookidoo MCP server on a homeserver in Docker, reachable over HTTPS
through an existing Caddy (Docker) reverse proxy, usable from remote MCP
clients — claude.ai custom connectors, Claude Code, and GitHub Copilot.

## Decisions

| Topic | Decision |
|---|---|
| Transport | FastMCP streamable HTTP (`MCP_TRANSPORT=http`), stdio remains the default for local dev |
| Auth | OAuth 2.1 via FastMCP `OIDCProxy` against the existing Authentik instance |
| Reverse proxy | Caddy (already running in Docker); MCP container joins Caddy's external Docker network, no published host ports |
| Image distribution | Built on the homeserver via `docker compose up --build` from a git clone |

## Why OIDCProxy (OAuth 2.1 analysis)

The MCP authorization spec requires of a remote server:

- **PKCE (S256)** for all clients — Authentik supports this.
- **Protected Resource Metadata (RFC 9728)** — the MCP server must serve
  `/.well-known/oauth-protected-resource`.
- **Resource Indicators (RFC 8707)** — tokens are audience-bound to the MCP
  server's canonical URL.
- **Dynamic Client Registration (RFC 7591)** — claude.ai and other clients
  expect to self-register with the authorization server.

Authentik does **not** support DCR yet (goauthentik/authentik#8751, milestoned
2026.8). A static bearer token is also not viable because claude.ai's custom
connector UI has no header/token field — OAuth only.

FastMCP's `OIDCProxy` closes the gap: the MCP server itself exposes a
spec-complete OAuth 2.1 surface (resource metadata, DCR endpoint, PKCE) and
proxies the actual login to Authentik using **one static OAuth client**
registered there manually. The Authentik client's redirect URI points at the
proxy's callback (`https://<public-host>/auth/callback`), so a single redirect
URI covers every MCP client. If Authentik ships native DCR later, switching to
FastMCP's thinner `RemoteAuthProvider` is possible but not required.

## Architecture

```
MCP client (claude.ai / Claude Code / Copilot)
        │  HTTPS + OAuth 2.1 (login proxied to Authentik)
        ▼
Caddy (Docker) ── TLS termination, reverse_proxy
        │  shared Docker network
        ▼
mcp-cookidoo container ── FastMCP, streamable HTTP on :8000
        │  OIDCProxy validates tokens against Authentik
        ▼
Cookidoo API (credentials from container env)
```

## Components

1. **`server.py` entrypoint** — reads `MCP_TRANSPORT` from env:
   - unset / `stdio` → current behavior, no auth (local dev unchanged).
   - `http` → streamable HTTP on `0.0.0.0:8000`. If the Authentik env vars
     are set, construct `OIDCProxy(config_url=AUTHENTIK_CONFIG_URL,
     client_id=..., client_secret=..., base_url=MCP_PUBLIC_URL)`.
   - Fail fast at startup if the auth env vars are only partially set —
     never silently start unauthenticated in HTTP mode when auth was
     intended.
2. **`Dockerfile`** — `python:3.13-slim`, non-root user, runtime deps only.
3. **`requirements.txt` split** — runtime deps stay (fastmcp pinned to a
   current 2.x for OIDCProxy support); `ruff`/`black` move to
   `requirements-dev.txt`.
4. **`compose.yaml`** — one service; `env_file: .env`; no `ports:`; joins
   Caddy's external network; `restart: unless-stopped`; healthcheck against
   the HTTP endpoint.
5. **`.env.example`** — extended with `MCP_TRANSPORT`, `MCP_PUBLIC_URL`,
   `AUTHENTIK_CONFIG_URL`, `AUTHENTIK_CLIENT_ID`, `AUTHENTIK_CLIENT_SECRET`.
6. **Docs** — README section + Caddyfile snippet covering: Authentik
   provider/application setup (redirect URI = `<MCP_PUBLIC_URL>/auth/callback`),
   Caddy `reverse_proxy` block, and connecting from claude.ai, Claude Code,
   and Copilot.

## Constraints & error handling

- `MCP_PUBLIC_URL` must exactly match the URL clients use (canonical
  resource URI per RFC 8707) or token audience validation fails — documented
  prominently.
- Partial auth config → startup error with a clear message.
- Cookidoo credentials remain env-only, never baked into the image.

## Testing

- Build the image locally; run with `MCP_TRANSPORT=http` and auth disabled;
  connect with `claude mcp add --transport http` or MCP Inspector and
  exercise the tools.
- The full Authentik OAuth flow is verified on the homeserver, since it
  requires the real public URL and TLS.

## Out of scope

- Tool logic changes, including the `connect_to_cookidoo` global-session
  pattern (acceptable for single-user use; session lives until container
  restart, token refresh handled by cookidoo-api).
- CI / registry publishing.
- Native Authentik DCR migration (future option).
