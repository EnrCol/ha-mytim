"""MyTIM for Home Assistant: session kept alive with the portal's own OAuth refresh token."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_interval

from .card_resource import async_unregister_card
from .const import DOMAIN, SESSION_CHECK_INTERVAL
from .coordinator import MyTimCoordinator
from .invoice_view import CARD_PATH, async_register_invoice_features
from .pairing import register
from .session import session_store

PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type MyTimConfigEntry = ConfigEntry[MyTimCoordinator]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Once per run: invoice card, authenticated PDF endpoint and download_invoices action."""
    register(hass)
    await async_register_invoice_features(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MyTimConfigEntry) -> bool:
    coordinator = MyTimCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    entry.async_on_unload(
        async_track_time_interval(hass, coordinator.async_check_session, SESSION_CHECK_INTERVAL)
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MyTimConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: MyTimConfigEntry) -> None:
    """Forget the stored tokens and the dashboard resource of the card with the entry."""
    await session_store(hass).async_remove()
    await async_unregister_card(hass, CARD_PATH)
