"""Serve archived MyTIM files to Home Assistant administrators."""
from pathlib import Path

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.components.http.const import KEY_HASS_USER

from .archive import PDF_NAME


class MyTimPDFView(HomeAssistantView):
    url = "/api/mytim/invoice/{name}"
    name = "api:mytim:invoice"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass

    async def get(self, request, name):
        if not request[KEY_HASS_USER].is_admin:
            raise web.HTTPForbidden
        if not PDF_NAME.fullmatch(name):
            raise web.HTTPNotFound
        path = Path(self.hass.config.path(".mytim-probe", "pdfs", name))
        if not await self.hass.async_add_executor_job(path.is_file):
            raise web.HTTPNotFound
        return web.FileResponse(path, headers={
            "Content-Disposition": f'inline; filename="{name}"',
            "Content-Type": "application/pdf",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })
