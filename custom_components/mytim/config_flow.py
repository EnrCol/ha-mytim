"""Pair Home Assistant with a MyTIM session from a refresh token obtained in the user's browser.

The TIM login page has a reCAPTCHA: the login itself stays manual. The bookmarklet in the README asks the
portal's SSO for a fresh token pair after that login; the refresh token is pasted here and rotated at once,
so the copy left in the clipboard is useless.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import MyTimAuthError, MyTimError, refresh
from .const import CONF_REFRESH_TOKEN, DOMAIN
from .session import apply_tokens, session_store

SCHEMA = vol.Schema({
    vol.Required(CONF_REFRESH_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
})


class MyTimConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 2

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
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (error := await self._pair(user_input[CONF_REFRESH_TOKEN])):
                return self.async_create_entry(title="MyTIM", data={})
            errors["base"] = error
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (error := await self._pair(user_input[CONF_REFRESH_TOKEN])):
                return self.async_update_reload_and_abort(self._get_reauth_entry(), data={})
            errors["base"] = error
        return self.async_show_form(step_id="reauth_confirm", data_schema=SCHEMA, errors=errors)
