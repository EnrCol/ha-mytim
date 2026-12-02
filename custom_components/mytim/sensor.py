"""Expose MyTIM session health, latest invoice and mobile balance."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import CURRENCY_EURO
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities([
        MyTimSessionSensor(coordinator), MyTimInvoiceSensor(coordinator),
        MyTimCreditSensor(coordinator),
    ])


class MyTimSessionSensor(CoordinatorEntity, SensorEntity):
    _attr_name = "MyTIM Sessione"
    _attr_unique_id = "mytim_session"

    @property
    def native_value(self):
        return self.coordinator.data["status"]

    @property
    def extra_state_attributes(self):
        return {"ultimo_controllo": self.coordinator.data["checked_at"]}


class MyTimInvoiceSensor(CoordinatorEntity, SensorEntity):
    _attr_name = "MyTIM Ultima fattura"
    _attr_unique_id = "mytim_latest_invoice"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY_EURO

    @property
    def native_value(self):
        invoices = self.coordinator.data.get("invoices", [])
        return invoices[0]["amount"] if invoices else None

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        invoices = data.get("invoices", [])
        return {
            "url_pdf": f"/api/mytim/invoice/{data['pdf']}" if data.get("pdf") else None,
            "ultima_fattura": invoices[0] if invoices else None,
            "storico": invoices,
            "lettura": data.get("invoices_status"),
            "pdf": data.get("pdf"),
            "download_pdf": data.get("pdf_status"),
            "archivio_pdf": data.get("archive_status"),
        }


class MyTimCreditSensor(CoordinatorEntity, SensorEntity):
    _attr_name = "MyTIM Credito SIM"
    _attr_unique_id = "mytim_mobile_credit"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY_EURO

    @property
    def native_value(self):
        return self.coordinator.data.get("credit")

    @property
    def extra_state_attributes(self):
        return {"lettura": self.coordinator.data.get("credit_status")}
