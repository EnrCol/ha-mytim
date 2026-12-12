"""Native HTTP PDF path uses HA's real authentication middleware."""
from datetime import timedelta
from unittest.mock import AsyncMock

from homeassistant.components.http.auth import async_sign_path
from homeassistant.setup import async_setup_component

from custom_components.mytim import invoice_view as iv


async def test_native_signed_invoice(hass, hass_client_no_auth, hass_access_token, monkeypatch):
    assert await async_setup_component(hass, "http", {})
    pdf = b"%PDF-1.7 synthetic"
    monkeypatch.setattr(iv, "find_invoice", lambda hass, number: object() if number == "INV_1" else None)
    fetch = AsyncMock(return_value=(None, pdf))
    monkeypatch.setattr(iv, "async_get_pdf", fetch)
    monkeypatch.setattr(iv, "_refresh_flags", AsyncMock())
    hass.http.register_view(iv.MyTimInvoicePDFView(hass))
    refresh = hass.auth.async_validate_access_token(hass_access_token)
    path = "/api/mytim/invoice/INV_1?download=1"
    signed = async_sign_path(hass, path, timedelta(seconds=120), refresh_token_id=refresh.id)
    expired = async_sign_path(hass, path, timedelta(seconds=-1), refresh_token_id=refresh.id)
    client = await hass_client_no_auth()
    assert (await client.get(path)).status == 401
    assert (await client.get(expired)).status == 401
    assert (await client.get(signed.replace("INV_1", "INV_2"))).status == 401
    fetch.assert_not_awaited()
    response = await client.get(signed)
    assert response.status == 200 and await response.read() == pdf
    assert response.headers["Content-Disposition"] == 'attachment; filename="TIM_INV_1.pdf"'
    assert response.headers["Cache-Control"] == "no-store, private"
