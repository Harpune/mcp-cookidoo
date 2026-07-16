# Docker Remote MCP (Caddy + Authentik) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run the Cookidoo MCP server in Docker with FastMCP HTTP transport and OAuth 2.1 auth (Authentik via FastMCP `OIDCProxy`), reachable through an existing Caddy (Docker) reverse proxy.

**Architecture:** `server.py` gains an env-driven entrypoint: default stdio (local dev unchanged), `MCP_TRANSPORT=http` serves streamable HTTP on `0.0.0.0:8000` with an optional `OIDCProxy` auth provider built from Authentik env vars. A new `config.py` validates env config (fail-fast on partial auth config). Docker image is built on the homeserver; the container joins Caddy's external network with no published ports.

**Tech Stack:** Python 3.13, FastMCP ≥3.0 (OIDCProxy, streamable HTTP), cookidoo-api, Docker Compose, Caddy, Authentik (OIDC).

**Spec:** `docs/superpowers/specs/2026-07-16-docker-remote-mcp-design.md`

## Global Constraints

- `fastmcp>=3.0.0` (OIDCProxy + v3 `run(transport=...)` API); `cookidoo-api>=0.17.0` unchanged.
- Auth env vars: `MCP_PUBLIC_URL`, `AUTHENTIK_CONFIG_URL`, `AUTHENTIK_CLIENT_ID`, `AUTHENTIK_CLIENT_SECRET` — all four or none; partial set MUST abort startup with a clear error.
- Default transport stays `stdio`; nothing about local dev workflow changes when `MCP_TRANSPORT` is unset.
- Container: `python:3.13-slim`, non-root user, no secrets baked into the image, no published host ports (Caddy proxies over the shared Docker network).
- `MCP_PUBLIC_URL` must exactly match the public URL clients use (canonical resource URI, RFC 8707) — document this.
- Conventional commits (`feat:`, `docs:`, `chore:`).

---

### Task 1: Config module (env parsing + fail-fast validation)

**Files:**
- Create: `config.py`
- Create: `tests/test_config.py`
- Modify: `requirements.txt` (runtime deps only, pin fastmcp)
- Create: `requirements-dev.txt` (dev/test deps)

**Interfaces:**
- Produces: `config.load_http_settings(environ: Mapping[str, str]) -> HttpSettings` where `HttpSettings(host: str, port: int, auth: AuthSettings | None)` and `AuthSettings(public_url: str, config_url: str, client_id: str, client_secret: str)`. Raises `ValueError` naming the missing vars when auth config is partial. Constant `config.AUTH_ENV_VARS: tuple[str, ...]`.

- [ ] **Step 1: Split requirements**

Replace `requirements.txt` with:

```
fastmcp>=3.0.0
cookidoo-api>=0.17.0
python-dotenv>=1.0.0
pydantic>=2.0.0
```

Create `requirements-dev.txt`:

```
-r requirements.txt
pytest>=8.0.0
ruff>=0.1.0
black>=23.0.0
```

- [ ] **Step 2: Install dev deps into the venv**

Run: `./venv/bin/pip install -r requirements-dev.txt`
Expected: installs successfully; `./venv/bin/python -c "import fastmcp; print(fastmcp.__version__)"` prints a 3.x version.

- [ ] **Step 3: Write the failing tests**

Create `tests/test_config.py`:

```python
"""Tests for HTTP/auth environment configuration."""

import pytest

from config import AUTH_ENV_VARS, load_http_settings

FULL_AUTH_ENV = {
    "MCP_PUBLIC_URL": "https://cookidoo.example.com/",
    "AUTHENTIK_CONFIG_URL": "https://auth.example.com/application/o/cookidoo-mcp/.well-known/openid-configuration",
    "AUTHENTIK_CLIENT_ID": "abc123",
    "AUTHENTIK_CLIENT_SECRET": "s3cret",
}


def test_defaults_without_auth():
    settings = load_http_settings({})
    assert settings.host == "0.0.0.0"
    assert settings.port == 8000
    assert settings.auth is None


def test_full_auth_config():
    settings = load_http_settings(FULL_AUTH_ENV)
    assert settings.auth is not None
    assert settings.auth.public_url == "https://cookidoo.example.com"
    assert settings.auth.config_url == FULL_AUTH_ENV["AUTHENTIK_CONFIG_URL"]
    assert settings.auth.client_id == "abc123"
    assert settings.auth.client_secret == "s3cret"


@pytest.mark.parametrize("missing", AUTH_ENV_VARS)
def test_partial_auth_config_fails(missing):
    env = {k: v for k, v in FULL_AUTH_ENV.items() if k != missing}
    with pytest.raises(ValueError) as exc:
        load_http_settings(env)
    assert missing in str(exc.value)


def test_blank_value_counts_as_missing():
    env = dict(FULL_AUTH_ENV, AUTHENTIK_CLIENT_SECRET="   ")
    with pytest.raises(ValueError) as exc:
        load_http_settings(env)
    assert "AUTHENTIK_CLIENT_SECRET" in str(exc.value)


def test_custom_host_and_port():
    settings = load_http_settings({"MCP_HOST": "127.0.0.1", "MCP_PORT": "9000"})
    assert settings.host == "127.0.0.1"
    assert settings.port == 9000
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `./venv/bin/python -m pytest tests/test_config.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'config'`

- [ ] **Step 5: Implement `config.py`**

```python
"""
Configuration for running the MCP server over HTTP.

Parses transport and Authentik OAuth settings from environment variables.
"""

from dataclasses import dataclass
from typing import Mapping, Optional

AUTH_ENV_VARS = (
    "MCP_PUBLIC_URL",
    "AUTHENTIK_CONFIG_URL",
    "AUTHENTIK_CLIENT_ID",
    "AUTHENTIK_CLIENT_SECRET",
)


@dataclass(frozen=True)
class AuthSettings:
    public_url: str
    config_url: str
    client_id: str
    client_secret: str


@dataclass(frozen=True)
class HttpSettings:
    host: str
    port: int
    auth: Optional[AuthSettings]


def load_http_settings(environ: Mapping[str, str]) -> HttpSettings:
    """
    Read HTTP transport settings from environment variables.

    The four AUTH_ENV_VARS must be set together: all four enables OAuth via
    Authentik, none disables auth. Anything in between raises ValueError so
    the server never silently starts unauthenticated when auth was intended.
    """
    values = {name: environ.get(name, "").strip() for name in AUTH_ENV_VARS}
    provided = [name for name, value in values.items() if value]

    if provided and len(provided) < len(AUTH_ENV_VARS):
        missing = [name for name in AUTH_ENV_VARS if not values[name]]
        raise ValueError(
            "Incomplete auth configuration. Missing: "
            + ", ".join(missing)
            + ". Set all of "
            + ", ".join(AUTH_ENV_VARS)
            + " to enable OAuth, or none to disable auth."
        )

    auth = None
    if provided:
        auth = AuthSettings(
            public_url=values["MCP_PUBLIC_URL"].rstrip("/"),
            config_url=values["AUTHENTIK_CONFIG_URL"],
            client_id=values["AUTHENTIK_CLIENT_ID"],
            client_secret=values["AUTHENTIK_CLIENT_SECRET"],
        )

    return HttpSettings(
        host=environ.get("MCP_HOST", "0.0.0.0"),
        port=int(environ.get("MCP_PORT", "8000")),
        auth=auth,
    )
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `./venv/bin/python -m pytest tests/test_config.py -v`
Expected: all 8 tests PASS (2 + 4 parametrized + 1 + 1)

- [ ] **Step 7: Commit**

```bash
git add config.py tests/test_config.py requirements.txt requirements-dev.txt
git commit -m "feat: add env config module for HTTP transport and Authentik auth"
```

---

### Task 2: Server entrypoint (transport selection, auth wiring, health route)

**Files:**
- Modify: `server.py` (imports + FastMCP init at top, `main()` at bottom)
- Modify: `.env.example`

**Interfaces:**
- Consumes: `config.load_http_settings` (Task 1).
- Produces: `python server.py` runs stdio by default, HTTP when `MCP_TRANSPORT=http`; unauthenticated `GET /health` returns `200 OK` in HTTP mode.

- [ ] **Step 1: Rework the top of `server.py`**

Replace lines 1–17 (docstring through the `_cookidoo_api = None` module state) with:

```python
"""
Cookidoo MCP Server

Main server file containing MCP tool definitions for interacting with Cookidoo.
Runs over stdio by default; set MCP_TRANSPORT=http for remote deployments
(optionally with OAuth via Authentik, see config.py).
"""

import json
import logging
import os

from dotenv import load_dotenv
from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from config import load_http_settings
from cookidoo_service import CookidooService, load_cookidoo_credentials
from schemas import CustomRecipe

load_dotenv()
logger = logging.getLogger(__name__)


def _build_auth():
    """Build the OIDC proxy auth provider if Authentik env vars are set."""
    settings = load_http_settings(os.environ)
    if settings.auth is None:
        return None
    # Imported lazily: only needed when auth is configured.
    from fastmcp.server.auth.oidc_proxy import OIDCProxy

    return OIDCProxy(
        config_url=settings.auth.config_url,
        client_id=settings.auth.client_id,
        client_secret=settings.auth.client_secret,
        base_url=settings.auth.public_url,
    )


# Initialize FastMCP server
mcp = FastMCP("cookidoo-mcp-server", auth=_build_auth())


@mcp.custom_route("/health", methods=["GET"])
async def health_check(request: Request) -> PlainTextResponse:
    # Unauthenticated on purpose: used by the Docker healthcheck.
    return PlainTextResponse("OK")


# Module-level state to store the authenticated session
_cookidoo_service: CookidooService | None = None
_cookidoo_api = None
```

Note: the existing `import json` on old line 10 is covered by the new import block — make sure it isn't duplicated.

- [ ] **Step 2: Append `main()` at the bottom of `server.py`**

```python
def main() -> None:
    transport = os.getenv("MCP_TRANSPORT", "stdio")

    if transport == "stdio":
        mcp.run()
    elif transport == "http":
        settings = load_http_settings(os.environ)
        if settings.auth is None:
            logger.warning(
                "Running HTTP transport WITHOUT authentication - "
                "do not expose this server publicly."
            )
        mcp.run(transport="http", host=settings.host, port=settings.port)
    else:
        raise SystemExit(
            f"Unsupported MCP_TRANSPORT: {transport!r} (use 'stdio' or 'http')"
        )


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Update `.env.example`**

```
# Cookidoo Credentials
COOKIDOO_EMAIL=your-email@example.com
COOKIDOO_PASSWORD=your-password-here

# Transport: "stdio" (default, local dev) or "http" (Docker / remote)
#MCP_TRANSPORT=http

# --- OAuth via Authentik (HTTP mode only; set ALL FOUR or none) ---
# Public URL clients use to reach this server. Must match EXACTLY
# (scheme, host, no trailing slash) or token validation fails (RFC 8707).
#MCP_PUBLIC_URL=https://cookidoo.example.com
# Authentik provider's OIDC discovery URL:
#AUTHENTIK_CONFIG_URL=https://auth.example.com/application/o/<app-slug>/.well-known/openid-configuration
#AUTHENTIK_CLIENT_ID=<client-id-from-authentik-provider>
#AUTHENTIK_CLIENT_SECRET=<client-secret-from-authentik-provider>
```

- [ ] **Step 4: Verify config tests still pass and stdio import is clean**

Run: `./venv/bin/python -m pytest tests/ -v && ./venv/bin/python -c "import server; print('import ok')"`
Expected: tests PASS; `import ok` printed (no auth vars set locally, so no OIDC fetch).

- [ ] **Step 5: Verify HTTP mode end-to-end (no auth)**

Run:
```bash
MCP_TRANSPORT=http ./venv/bin/python server.py &
sleep 3
curl -s http://127.0.0.1:8000/health
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8000/mcp/
kill %1
```
Expected: `OK` from `/health`; a non-404 status from `/mcp/` (406/400 is fine — MCP endpoint requires proper headers); startup log shows the no-auth warning.

- [ ] **Step 6: Verify partial auth config fails fast**

Run: `MCP_TRANSPORT=http MCP_PUBLIC_URL=https://x.example ./venv/bin/python server.py; echo "exit=$?"`
Expected: traceback/`ValueError` naming the three missing `AUTHENTIK_*` vars, non-zero exit.

- [ ] **Step 7: Commit**

```bash
git add server.py .env.example
git commit -m "feat: add HTTP transport entrypoint with Authentik OIDC proxy auth"
```

---

### Task 3: Dockerfile + .dockerignore

**Files:**
- Create: `Dockerfile`
- Create: `.dockerignore`

**Interfaces:**
- Consumes: `python server.py` entrypoint with `MCP_TRANSPORT=http` (Task 2).
- Produces: image `mcp-cookidoo` serving HTTP on container port 8000.

- [ ] **Step 1: Create `.dockerignore`**

```
venv/
.git/
.env
__pycache__/
.ruff_cache/
docs/
tests/
requirements-dev.txt
*.md
```

- [ ] **Step 2: Create `Dockerfile`**

```dockerfile
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py cookidoo_service.py schemas.py config.py ./

RUN useradd --create-home appuser
USER appuser

ENV MCP_TRANSPORT=http
EXPOSE 8000

CMD ["python", "server.py"]
```

- [ ] **Step 3: Build and smoke-test the image**

Run:
```bash
docker build -t mcp-cookidoo:test .
docker run -d --rm --name mcp-cookidoo-test -p 127.0.0.1:8000:8000 \
  -e COOKIDOO_EMAIL=test@example.com -e COOKIDOO_PASSWORD=test \
  mcp-cookidoo:test
sleep 3
curl -s http://127.0.0.1:8000/health
docker logs mcp-cookidoo-test
docker stop mcp-cookidoo-test
```
Expected: build succeeds; `/health` returns `OK`; logs show server on `0.0.0.0:8000` with the no-auth warning.

- [ ] **Step 4: Commit**

```bash
git add Dockerfile .dockerignore
git commit -m "feat: add Dockerfile for HTTP deployment"
```

---

### Task 4: compose.yaml (Caddy network + healthcheck)

**Files:**
- Create: `compose.yaml`

**Interfaces:**
- Consumes: `Dockerfile` (Task 3), `/health` route (Task 2).
- Produces: service `mcp-cookidoo` on the external `caddy` Docker network, reachable by Caddy as `mcp-cookidoo:8000`.

- [ ] **Step 1: Create `compose.yaml`**

```yaml
services:
  mcp-cookidoo:
    build: .
    container_name: mcp-cookidoo
    env_file: .env
    environment:
      MCP_TRANSPORT: http
    restart: unless-stopped
    networks:
      - caddy
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 10s

networks:
  # Shared network the Caddy container is attached to.
  # If your Caddy network has a different name, change it here AND in the
  # `networks:` list above.
  caddy:
    external: true
```

- [ ] **Step 2: Validate the compose file**

Run: `docker compose config --quiet && echo valid`
Expected: `valid`. (`docker compose up` needs the external `caddy` network, which exists only on the homeserver — full bring-up happens there.)

- [ ] **Step 3: Commit**

```bash
git add compose.yaml
git commit -m "feat: add compose file joining Caddy network with healthcheck"
```

---

### Task 5: Deployment docs (README, Caddyfile, Authentik, MCP clients)

**Files:**
- Modify: `README.md` (append deployment section)

**Interfaces:**
- Consumes: everything above; documents env vars from Task 1/2 and compose from Task 4.

- [ ] **Step 1: Append to `README.md`**

````markdown
## Remote deployment (Docker + Caddy + Authentik)

The server runs over stdio locally. For a homeserver deployment it runs as a
Docker container with FastMCP's streamable HTTP transport, protected by
OAuth 2.1: the server proxies logins to Authentik via FastMCP's `OIDCProxy`
(Authentik has no Dynamic Client Registration yet, which MCP clients such as
claude.ai require — the proxy provides it).

### 1. Authentik setup

1. **Applications → Providers → Create**: *OAuth2/OpenID Provider*
   - Authorization flow: your usual implicit/explicit consent flow
   - Client type: **Confidential**
   - Redirect URI (strict): `https://cookidoo.example.com/auth/callback`
     (your MCP public URL + `/auth/callback`)
   - Note the **Client ID** and **Client Secret**
2. **Applications → Applications → Create**: name e.g. `Cookidoo MCP`,
   slug `cookidoo-mcp`, bind the provider from step 1.
3. The OIDC config URL is
   `https://<authentik-host>/application/o/cookidoo-mcp/.well-known/openid-configuration`.

### 2. Server setup

```bash
git clone <this repo> && cd mcp-cookidoo
cp .env.example .env   # fill in Cookidoo credentials + the four auth vars
docker compose up -d --build
```

> **Important:** `MCP_PUBLIC_URL` must match the URL clients use *exactly*
> (scheme + host, no trailing slash). It is the OAuth resource identifier
> (RFC 8707); a mismatch breaks token validation.

The compose file joins the external Docker network `caddy` — adjust the name
in `compose.yaml` if your Caddy network is called differently.

### 3. Caddy

```caddyfile
cookidoo.example.com {
    reverse_proxy mcp-cookidoo:8000
}
```

Reload Caddy. The MCP endpoint is `https://cookidoo.example.com/mcp`.

### 4. Connect MCP clients

- **claude.ai / Claude Desktop:** Settings → Connectors → *Add custom
  connector* → URL `https://cookidoo.example.com/mcp`. Leave the OAuth
  client fields empty — discovery + dynamic registration are automatic.
  Click *Connect* and log in via Authentik.
- **Claude Code:**
  `claude mcp add --transport http cookidoo https://cookidoo.example.com/mcp`
  then run `/mcp` inside Claude Code to trigger the OAuth login.
- **VS Code / Copilot:** add to `mcp.json`:
  `{"servers": {"cookidoo": {"type": "http", "url": "https://cookidoo.example.com/mcp"}}}`
  — VS Code handles the OAuth flow on first use.

### Local development (unchanged)

Stdio, no auth: `python server.py` (or via `fastmcp run`). HTTP without auth
for quick tests: `MCP_TRANSPORT=http python server.py` — the server logs a
warning; never expose that publicly.
````

- [ ] **Step 2: Commit**

```bash
git add README.md
git commit -m "docs: add Docker/Caddy/Authentik deployment guide"
```

---

## Verification checklist (after all tasks)

- [ ] `./venv/bin/python -m pytest tests/ -v` — all pass
- [ ] `./venv/bin/ruff check .` — clean (or only pre-existing findings)
- [ ] Docker image builds; `/health` returns OK in container
- [ ] `docker compose config --quiet` — valid
- [ ] Homeserver-only (manual, documented): full OAuth flow from claude.ai via Authentik
