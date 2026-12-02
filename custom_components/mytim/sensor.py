"""MyTIM session sensors: whether the token chain is alive, and its last rotation."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import MyTimCoordinator


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator: MyTimCoordinator = entry.runtime_data
    async_add_entities([MyTimSessionSensor(coordinator), MyTimLastRefreshSensor(coordinator)])


class MyTimSessionSensor(CoordinatorEntity[MyTimCoordinator], SensorEntity):
    _attr_name = "MyTIM Sessione"
    _attr_unique_id = "mytim_session"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["attiva", "api_rifiutata", "errore"]
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def native_value(self):
        data = self.coordinator.data
        if data["api_status"] == 200:
            return "attiva"
        if data["api_status"] in (401, 403):
            return "api_rifiutata"
        return "errore"

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        iso = lambda value: value.isoformat() if value else None  # noqa: E731
        return {
            "collegata_il": iso(data["paired_at"]),
            "durata_catena_ore": data["chain_hours"],
            "rinnovi": data["refresh_count"],
            "token_valido_fino": iso(data["expires_at"]),
            "api_http": data["api_status"],
            "ultimo_errore": data["last_error"],
            "ultimo_errore_il": iso(data["last_error_at"]),
        }


class MyTimLastRefreshSensor(CoordinatorEntity[MyTimCoordinator], SensorEntity):
    _attr_name = "MyTIM Ultimo rinnovo"
    _attr_unique_id = "mytim_last_refresh"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        return self.coordinator.data["last_refresh_at"]
