"""Keep the MyTIM session alive by rotating the refresh token before the access token expires."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import MyTimAuthError, MyTimError, profile_status, refresh
from .const import DOMAIN, REFRESH_INTERVAL, REFRESH_MARGIN
from .session import apply_tokens, parse, session_store

_LOGGER = logging.getLogger(__name__)
RETRY_INTERVAL = timedelta(minutes=15)


class MyTimCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN, config_entry=entry, update_interval=REFRESH_INTERVAL
        )
        self._store = session_store(hass)
        self._state: dict[str, Any] = {}

    async def _async_setup(self) -> None:
        self._state = await self._store.async_load() or {}
        if not self._state.get("refresh_token"):
            raise ConfigEntryAuthFailed("no MyTIM session stored")

    async def _async_update_data(self) -> dict[str, Any]:
        session = async_get_clientsession(self.hass)
        expires_at = parse(self._state.get("expires_at"))
        due = expires_at is None or expires_at - dt_util.utcnow() < REFRESH_INTERVAL - REFRESH_MARGIN
        # The first run after a restart only rotates when the stored access token is getting old.
        if due or self.data is not None:
            try:
                tokens = await refresh(session, self._state["refresh_token"])
            except MyTimAuthError as err:
                await self._record_error(str(err))
                _LOGGER.warning("MyTIM: session ended after %s refreshes: %s",
                                self._state.get("refresh_count", 0), err)
                raise ConfigEntryAuthFailed(str(err)) from None
            except MyTimError as err:
                await self._record_error(str(err))
                self.update_interval = RETRY_INTERVAL
                raise UpdateFailed(str(err)) from None
            # Save first: the previous refresh token is no longer valid.
            apply_tokens(self._state, tokens)
            await self._store.async_save(self._state)
            _LOGGER.debug("MyTIM: refresh %s ok, access token until %s",
                          self._state["refresh_count"], self._state["expires_at"])
        self.update_interval = REFRESH_INTERVAL
        try:
            status = await profile_status(session, self._state["access_token"])
        except MyTimError as err:
            status = None
            _LOGGER.debug("MyTIM: profile check failed: %s", err)
        self._state["api_status"] = status
        self._state["api_checked_at"] = dt_util.utcnow().isoformat()
        await self._store.async_save(self._state)
        return self.snapshot()

    async def _record_error(self, message: str) -> None:
        self._state["last_error"] = message
        self._state["last_error_at"] = dt_util.utcnow().isoformat()
        await self._store.async_save(self._state)

    def snapshot(self) -> dict[str, Any]:
        """Session facts for the entities: never the tokens."""
        paired = parse(self._state.get("paired_at"))
        return {
            "paired_at": paired,
            "last_refresh_at": parse(self._state.get("last_refresh_at")),
            "expires_at": parse(self._state.get("expires_at")),
            "refresh_count": self._state.get("refresh_count", 0),
            "chain_hours": round((dt_util.utcnow() - paired).total_seconds() / 3600, 1) if paired else None,
            "api_status": self._state.get("api_status"),
            "last_error": self._state.get("last_error"),
            "last_error_at": parse(self._state.get("last_error_at")),
        }
