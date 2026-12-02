"""MyTIM session monitor for Home Assistant Test."""
import asyncio
import json
from datetime import timedelta

from homeassistant.const import Platform
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
import logging

DOMAIN = "mytim"
PLATFORMS = [Platform.SENSOR]
LOGGER = logging.getLogger(__name__)


async def async_check(hass):
    socket_path = hass.config.path(".mytim-probe", "check.sock")
    try:
        async with asyncio.timeout(75):
            reader, writer = await asyncio.open_unix_connection(socket_path)
            try:
                writer.write(b"check\n")
                await writer.drain()
                return json.loads(await reader.readline())
            finally:
                writer.close()
                await writer.wait_closed()
    except (OSError, ValueError, TimeoutError) as err:
        raise UpdateFailed("MyTIM session probe unavailable") from err


class MyTimCoordinator(DataUpdateCoordinator):
    async def _async_update_data(self):
        return await async_check(self.hass)


async def async_setup_entry(hass, entry):
    coordinator = MyTimCoordinator(
        hass, LOGGER, name="MyTIM", config_entry=entry,
        update_interval=timedelta(days=1),
    )
    entry.runtime_data = coordinator
    coordinator.async_set_updated_data(entry.data["initial_check"])
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
