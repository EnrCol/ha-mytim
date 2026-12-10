"""Authenticated PDF endpoint, bundled Lovelace card and download_invoices action."""
from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol
from aiohttp import web
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.lovelace.resources import ResourceStorageCollection
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .invoices import NUMBER_RE, InvoiceError, async_download_missing, async_get_pdf, find_invoice

_LOGGER = logging.getLogger(__name__)
SERVICE_DOWNLOAD = "download_invoices"
CARD_PATH = "/mytim_static/mytim-invoice-card.js"
CARD_VERSION = "0.5.3b1"
PDF_HEADERS = {
    "Content-Type": "application/pdf",
    "Cache-Control": "no-store, private",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
_STATUS = {"unavailable": 503, "not_found": 404, "storage": 500, "bad_path": 404, "not_pdf": 502}


class MyTimInvoicePDFView(HomeAssistantView):
    """Serve invoice PDFs to authenticated Home Assistant users, for the loaded MyTIM account only."""

    url = "/api/mytim/invoice/{number}"
    name = "api:mytim:invoice"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    async def get(self, request: web.Request, number: str) -> web.StreamResponse:
        if not NUMBER_RE.fullmatch(number):
            raise web.HTTPNotFound()
        ref = find_invoice(self._hass, number)
        if ref is None:
            raise web.HTTPNotFound()
        try:
            path, data = await async_get_pdf(self._hass, ref)
        except InvoiceError as err:
            return web.json_response({"error": err.reason, "message": str(err)},
                                     status=_STATUS.get(err.reason, 503),
                                     headers={"Cache-Control": "no-store"})
        await _refresh_flags(self._hass)
        disposition = "attachment" if request.query.get("download") == "1" else "inline"
        headers = {**PDF_HEADERS, "Content-Disposition": f'{disposition}; filename="TIM_{number}.pdf"'}
        if path is not None:
            return web.FileResponse(path, headers=headers)
        return web.Response(body=data, headers=headers)


async def _refresh_flags(hass: HomeAssistant) -> None:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        await entry.runtime_data.async_update_archive_flags()


async def _register_card(hass: HomeAssistant) -> None:
    www = Path(__file__).parent / "www"
    await hass.http.async_register_static_paths([
        StaticPathConfig(CARD_PATH, str(www / "mytim-invoice-card.js"), False),
        # Bundled pdf.js 4.10.38 (versioned URL, immutable content): no CDN, the PDF never leaves HA.
        StaticPathConfig("/mytim_static/pdfjs", str(www / "pdfjs"), True),
    ])
    card_url = f"{CARD_PATH}?v={CARD_VERSION}"
    lovelace_data = hass.data.get(LOVELACE_DATA)
    resources = lovelace_data.resources if lovelace_data else None
    if isinstance(resources, ResourceStorageCollection):
        await resources.async_get_info()
        existing = next((item for item in resources.async_items()
                         if (item.get("url") or "").split("?")[0] == CARD_PATH), None)
        if existing is None:
            await resources.async_create_item({"res_type": "module", "url": card_url})
        elif existing.get("url") != card_url or existing.get("type") != "module":
            await resources.async_update_item(existing["id"], {"res_type": "module", "url": card_url})
    else:
        add_extra_js_url(hass, card_url)


async def async_register_invoice_features(hass: HomeAssistant) -> None:
    await _register_card(hass)
    hass.http.register_view(MyTimInvoicePDFView(hass))

    async def _download(call: ServiceCall) -> dict:
        number = str(call.data.get("invoice_number") or "").strip() or None
        if number is not None and not NUMBER_RE.fullmatch(number):
            raise HomeAssistantError("MyTIM: numero fattura non valido")
        try:
            result = await async_download_missing(hass, number)
        except InvoiceError as err:
            raise HomeAssistantError(f"MyTIM: {err}") from None
        await _refresh_flags(hass)
        _LOGGER.info("MyTIM PDF: salvate=%s, già presenti=%s, errori=%s",
                     result["saved"], result["present"], result["errors"])
        if result["errors"]:
            raise HomeAssistantError(
                f"MyTIM: {result['errors']} fatture non archiviate. "
                "Ritenta l'azione; i PDF già presenti vengono saltati."
            )
        return result

    hass.services.async_register(
        DOMAIN, SERVICE_DOWNLOAD, _download,
        schema=vol.Schema({vol.Optional("invoice_number"): cv.string}),
        supports_response=SupportsResponse.OPTIONAL,
    )
