"""Origin check of the browser hand-off behind a TLS-terminating proxy (needs Home Assistant Core installed)."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

pytest.importorskip("homeassistant")

from custom_components.mytim import pairing  # noqa: E402
from homeassistant.helpers.network import NoURLAvailableError  # noqa: E402


def origins(host, urls=(), cloud=False):
    def fake_get_url(hass, **kwargs):
        if not urls:
            raise NoURLAvailableError
        return urls[0] if kwargs.get("prefer_external") else urls[-1]

    with patch.object(pairing, "get_url", fake_get_url), \
            patch.object(pairing, "is_cloud_connection", return_value=cloud):
        return pairing.allowed_origins(object(), SimpleNamespace(host=host))


def test_tunnel_https_origin_on_plain_http_request():
    # Cloudflare tunnel -> http://host:8123, browser on https://ha.example.com
    assert "https://ha.example.com" in origins("ha.example.com")


def test_configured_urls_are_allowed():
    allowed = origins("192.168.4.60:8123", urls=("https://ha.example.com", "http://192.168.4.60:8123"))
    assert {"https://ha.example.com", "http://192.168.4.60:8123"} <= allowed


def test_foreign_origin_refused():
    allowed = origins("ha.example.com", urls=("https://ha.example.com",))
    assert "https://evil.example.net" not in allowed
    assert "https://ha.example.com.evil.net" not in allowed


@pytest.mark.parametrize("value,expected", [
    ("https://HA.example.com", "https://ha.example.com"),
    ("https://user@ha.example.com", None),
    ("null", None),
    ("ftp://ha.example.com", None),
    ("", None),
])
def test_origin_parsing(value, expected):
    assert pairing._origin(value) == expected
