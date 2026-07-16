# Cookidoo MCP Server

An MCP (Model Context Protocol) server for interacting with the Thermomix Cookidoo platform, built with `fastmcp`.

> **Disclaimer:** This is an unofficial project. The developers are not affiliated with, endorsed by, or connected to Cookidoo, Vorwerk, Thermomix, or any of their subsidiaries or trademarks.

## Features

- **Authentication**: Connect to your Cookidoo account securely
- **Recipe Details**: Fetch detailed recipe information by ID
- **Recipe Generation**: Structure new custom recipes
- **Recipe Upload**: Upload custom recipes to your Cookidoo account

## Setup

1. **Clone the repository and navigate to the project directory**

2. **Create a virtual environment and activate it:**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On macOS/Linux
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure your credentials:**
   ```bash
   cp .env.example .env
   # Edit .env with your Cookidoo credentials
   ```

5. **Run the MCP server:**
   ```bash
   fastmcp run server.py
   ```

## Available Tools

- `connect_to_cookidoo` - Authenticate with Cookidoo
- `get_recipe_details` - Get detailed recipe by ID
- `generate_recipe_structure` - Structure a new recipe
- `upload_custom_recipe` - Upload a recipe to Cookidoo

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

## Acknowledgments

This project is built on top of the [cookidoo-api](https://github.com/miaucl/cookidoo-api), which provides the Python interface to interact with the Cookidoo platform. Special thanks for making this integration possible!

## License

MIT
