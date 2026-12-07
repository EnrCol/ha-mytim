"""Keep the MyTIM session alive (refresh-token rotation) and read lines, invoices and credit."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import MyTimApi, MyTimAuthError, MyTimError, masked, refresh
from .const import DOMAIN, REAUTH_NOTIFICATION, REFRESH_INTERVAL, REFRESH_MARGIN, RENEW_BEFORE
from .invoices import InvoiceError, InvoiceRef, archived_numbers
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
        # Last good account data: a failed read keeps the previous values instead of blanking the sensors.
        self._account: dict[str, Any] = {"fixed": {}, "mobile": {}}

    async def _async_setup(self) -> None:
        self._state = await self._store.async_load() or {}
        if not self._state.get("refresh_token"):
            self._notify_reauth()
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
                self._notify_reauth()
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

        api = MyTimApi(session, self._state["access_token"])
        try:
            self._state["api_status"] = await api.profile_status()
        except MyTimError as err:
            self._state["api_status"] = None
            _LOGGER.debug("MyTIM: profile check failed: %s", err)
        self._state["api_checked_at"] = dt_util.utcnow().isoformat()
        await self._store.async_save(self._state)
        if self._state["api_status"] == 200:
            await self._read_account(api)
        await self._compute_archive_flags()
        return self.snapshot()

    def _notify_reauth(self) -> None:
        persistent_notification.async_create(
            self.hass,
            "Apri [MyTIM](/config/integrations/integration/mytim), avvia la riautenticazione "
            "e seleziona **Ricollega dal browser**. "
            "Accedi su MyTIM e usa lo stesso preferito.",
            title="MyTIM: sessione da ricollegare",
            notification_id=REAUTH_NOTIFICATION,
        )

    async def _read_account(self, api: MyTimApi) -> None:
        try:
            lines = await api.lines()
        except MyTimError as err:
            _LOGGER.warning("MyTIM: lines not read: %s", err)
            return
        for line in lines:
            section = self._account[line.kind].setdefault(line.number, {})
            section["stato_linea"] = line.status
            try:
                if line.kind == "fixed":
                    section.update(await api.invoices(line.number), read_status="ok")
                else:
                    section.update(await api.credit(line.number), read_status="ok")
            except MyTimError as err:
                section["read_status"] = "error"
                _LOGGER.warning("MyTIM: line %s not read: %s", masked(line.number), err)
            section["read_at"] = dt_util.utcnow()

    async def async_invoice_pdf(self, line: str, invoice: dict[str, Any]) -> bytes:
        """Download one invoice PDF with the current access token (used by the archive and the card)."""
        api = MyTimApi(async_get_clientsession(self.hass), self._state["access_token"])
        try:
            return await api.invoice_pdf(line, invoice)
        except MyTimError as err:
            raise InvoiceError("unavailable", f"PDF non scaricato da TIM: {err}") from None

    async def async_update_archive_flags(self) -> None:
        """Refresh the archived marks after an archive action and notify the entities.

        Never async_set_updated_data: it reschedules the next update, which would postpone
        the token rotation by REFRESH_INTERVAL every time an invoice is archived.
        """
        await self._compute_archive_flags()
        if self.data is not None:
            self.data = self.snapshot()
            self.async_update_listeners()

    def renewal_due(self) -> bool:
        """True when the access token expires within RENEW_BEFORE (or its expiry is unknown)."""
        if not self._state.get("refresh_token"):
            return False
        expires_at = parse(self._state.get("expires_at"))
        return expires_at is None or expires_at - dt_util.utcnow() < RENEW_BEFORE

    async def async_check_session(self, _now: Any = None) -> None:
        """Watchdog, independent of the coordinator schedule: rotate before the access token expires."""
        if self.data is not None and self.renewal_due():
            _LOGGER.debug("MyTIM: watchdog renewing the session")
            await self.async_refresh()

    async def _compute_archive_flags(self) -> None:
        """Mark which invoices are already archived (NAS or media folder), without calling TIM."""
        refs = [
            InvoiceRef(line, item)
            for line, section in self._account["fixed"].items()
            for item in section.get("invoices") or []
        ]
        archived = await archived_numbers(self.hass, refs)
        for section in self._account["fixed"].values():
            section["archived"] = sorted(
                item["numero"] for item in section.get("invoices") or [] if item["numero"] in archived
            )

    async def _record_error(self, message: str) -> None:
        self._state["last_error"] = message
        self._state["last_error_at"] = dt_util.utcnow().isoformat()
        await self._store.async_save(self._state)

    def snapshot(self) -> dict[str, Any]:
        """Session facts and account data for the entities: never the tokens."""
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
            "fixed": {line: dict(data) for line, data in self._account["fixed"].items()},
            "mobile": {line: dict(data) for line, data in self._account["mobile"].items()},
        }
