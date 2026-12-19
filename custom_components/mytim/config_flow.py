"""Connect MyTIM from the user's browser, with a manual session-code fallback."""
from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any
from urllib.parse import urlencode

import voluptuous as vol

from homeassistant.components import http, persistent_notification
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import MyTimAuthError, MyTimError, refresh
from .const import CONF_REFRESH_TOKEN, DOMAIN, REAUTH_NOTIFICATION
from .pairing import DATA_KEY, START_PATH, register
from .session import apply_tokens, session_store

SCHEMA = vol.Schema({
    vol.Required(CONF_REFRESH_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
})


def _frontend_base(hass) -> str:
    request = http.current_request.get()
    if request is not None:
        base = request.headers.get("HA-Frontend-Base", "").rstrip("/")
        if re.fullmatch(r"https?://[^/?#@\s]+", base):
            return base
    return get_url(hass).rstrip("/")


class MyTimConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 2
    _browser_error: str | None = None

    async def _pair(self, token: str) -> str | None:
        try:
            tokens = await refresh(async_get_clientsession(self.hass), token.strip())
        except MyTimAuthError:
            return "invalid_token"
        except MyTimError:
            return "cannot_connect"
        store = session_store(self.hass)
        await store.async_save(apply_tokens({}, tokens, paired=True))
        return None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return self.async_show_menu(step_id="user", menu_options=["browser", "manual"])

    async def async_step_browser(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._browser_step("browser", "browser_done", "manual", user_input)

    async def async_step_browser_done(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_create_entry(title="MyTIM", data={})

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._manual_step("manual", user_input)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return self.async_show_menu(step_id="reauth_confirm", menu_options=["reconnect", "reauth_manual"])

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self.async_step_reauth({})

    async def async_step_reconnect(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._browser_step("reconnect", "reconnect_done", "reauth_manual", user_input)

    async def async_step_reconnect_done(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        persistent_notification.async_dismiss(self.hass, REAUTH_NOTIFICATION)
        return self.async_update_reload_and_abort(self._get_reauth_entry(), data={})

    async def async_step_reauth_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._manual_step("reauth_manual", user_input)

    async def _browser_step(
        self, step_id: str, done: str, fallback: str, user_input: dict[str, Any] | None,
    ) -> ConfigFlowResult:
        if user_input is None:
            try:
                base = _frontend_base(self.hass)
            except NoURLAvailableError:
                self._browser_error = "no_url"
                return await self._manual_step(fallback, None)
            state = register(self.hass).issue(self.flow_id)
            query = urlencode({"flow_id": self.flow_id, "state": state})
            return self.async_external_step(step_id=step_id, url=f"{base}{START_PATH}?{query}")
        self._browser_error = await self._pair(user_input[CONF_REFRESH_TOKEN])
        return self.async_external_step_done(next_step_id=fallback if self._browser_error else done)

    async def _manual_step(self, step_id: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        error, self._browser_error = self._browser_error, None
        if user_input is not None:
            error = await self._pair(user_input[CONF_REFRESH_TOKEN])
            if not error:
                if step_id == "reauth_manual":
                    return await self.async_step_reconnect_done()
                return await self.async_step_browser_done()
        return self.async_show_form(
            step_id=step_id,
            data_schema=SCHEMA,
            errors={"base": error} if error else {},
            description_placeholders={"mytim_url": "https://mytim.tim.it"},
        )

    @callback
    def async_remove(self) -> None:
        if pending := self.hass.data.get(DATA_KEY):
            pending.discard_incomplete(self.flow_id)
