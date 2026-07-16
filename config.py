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
