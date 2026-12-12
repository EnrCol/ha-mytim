"""Authenticated PDF endpoint, bundled Lovelace card and download_invoices action."""
from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol
from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .card_resource import async_register_card
from .const import DOMAIN
from .invoices import NUMBER_RE, InvoiceError, async_download_missing, async_get_pdf, find_invoice

_LOGGER = logging.getLogger(__name__)
SERVICE_DOWNLOAD = "download_invoices"
CARD_PATH = "/mytim_static/mytim-invoice-card.js"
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


async def async_register_invoice_features(hass: HomeAssistant) -> None:
    await async_register_card(hass, CARD_PATH, Path(__file__).parent / "www" / "mytim-invoice-card.js", "/mytim_static/pdfjs")
    hass.http.register_view(MyTimInvoicePDFView(hass))

    async def _download(call: ServiceCall) -> dict:
        entry_id = call.data.get("config_entry_id")
        if entry_id and not any(e.entry_id == entry_id for e in hass.config_entries.async_loaded_entries(DOMAIN)):
            raise HomeAssistantError("MyTIM: account non caricato o inesistente")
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
        # Same response as the other utility integrations.
        return {"saved": result["saved"], "present": result["present"], "failed": result["errors"]}

    hass.services.async_register(
        DOMAIN, SERVICE_DOWNLOAD, _download,
        schema=vol.Schema({
            vol.Optional("config_entry_id"): cv.string,
            vol.Optional("invoice_number"): cv.string,
        }),
        supports_response=SupportsResponse.OPTIONAL,
    )
