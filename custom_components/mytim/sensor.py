"""Expose the result of the MyTIM session check."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([MyTimSessionSensor(entry.runtime_data)])


class MyTimSessionSensor(CoordinatorEntity, SensorEntity):
    _attr_name = "MyTIM Sessione"
    _attr_unique_id = "mytim_session"

    @property
    def native_value(self):
        return self.coordinator.data["status"]

    @property
    def extra_state_attributes(self):
        return {"ultimo_controllo": self.coordinator.data["checked_at"]}
