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
