"""MyTIM for Home Assistant: session kept alive with the portal's own OAuth refresh token."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import MyTimCoordinator
from .session import session_store

PLATFORMS = [Platform.SENSOR]

type MyTimConfigEntry = ConfigEntry[MyTimCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: MyTimConfigEntry) -> bool:
    coordinator = MyTimCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MyTimConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: MyTimConfigEntry) -> None:
    """Forget the stored tokens with the entry."""
    await session_store(hass).async_remove()
