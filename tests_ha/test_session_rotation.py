"""The refresh token must rotate before the access token expires, whatever else updates the entities."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.mytim.api import Tokens

ACCESS_LIFETIME = timedelta(hours=8)


def _tokens(n: int) -> Tokens:
    return Tokens(f"access-{n}", f"refresh-{n}", dt_util.utcnow() + ACCESS_LIFETIME)


async def _setup(hass: HomeAssistant, hass_storage) -> tuple[MockConfigEntry, AsyncMock]:
    now = dt_util.utcnow()
    hass_storage["mytim.session"] = {
        "version": 1, "minor_version": 1, "key": "mytim.session",
        "data": {"refresh_token": "refresh-0", "access_token": "access-0",
                 "expires_at": (now + ACCESS_LIFETIME).isoformat(), "paired_at": now.isoformat(),
                 "last_refresh_at": now.isoformat(), "refresh_count": 0},
    }
    calls = {"n": 0}

    async def fake_refresh(_session, token):
        calls["n"] += 1
        assert token == f"refresh-{calls['n'] - 1}", "an old refresh token was reused"
        return _tokens(calls["n"])

    refresh = AsyncMock(side_effect=fake_refresh)
    entry = MockConfigEntry(domain="mytim", unique_id="mytim", title="MyTIM", data={}, version=2)
    entry.add_to_hass(hass)
    with patch("custom_components.mytim.coordinator.refresh", refresh), \
         patch("custom_components.mytim.coordinator.MyTimApi.profile_status", AsyncMock(return_value=401)):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry, refresh


async def test_archive_action_does_not_postpone_rotation(
    hass: HomeAssistant, hass_storage, freezer: FrozenDateTimeFactory
) -> None:
    """Regression: 07:30 download_invoices pushed the 6 h update past the 8 h access token."""
    with patch("custom_components.mytim.coordinator.MyTimApi.profile_status", AsyncMock(return_value=401)):
        entry, refresh = await _setup(hass, hass_storage)
        coordinator = entry.runtime_data
        start = refresh.await_count  # fresh token on start-up: no rotation needed
        with patch("custom_components.mytim.coordinator.refresh", refresh):
            freezer.tick(timedelta(hours=5))
            async_fire_time_changed(hass)
            await hass.async_block_till_done()
            await coordinator.async_update_archive_flags()  # what download_invoices and the card do
            for _ in range(24):  # three hours, in 10-minute steps
                freezer.tick(timedelta(minutes=10))
                async_fire_time_changed(hass)
                await hass.async_block_till_done()
        assert refresh.await_count > start
        state = coordinator.snapshot()
        assert state["expires_at"] - dt_util.utcnow() > timedelta(hours=4)


async def test_watchdog_renews_even_without_coordinator_updates(
    hass: HomeAssistant, hass_storage, freezer: FrozenDateTimeFactory
) -> None:
    with patch("custom_components.mytim.coordinator.MyTimApi.profile_status", AsyncMock(return_value=401)):
        entry, refresh = await _setup(hass, hass_storage)
        coordinator = entry.runtime_data
        coordinator.update_interval = timedelta(days=1)  # simulate a lost or postponed schedule
        coordinator._schedule_refresh()
        with patch("custom_components.mytim.coordinator.refresh", refresh):
            for _ in range(48):  # eight hours
                freezer.tick(timedelta(minutes=10))
                async_fire_time_changed(hass)
                await hass.async_block_till_done()
        # Never let the access token expire: renewed within 2 h of its expiry each time.
        assert refresh.await_count >= 1
        assert coordinator.snapshot()["expires_at"] > dt_util.utcnow()
