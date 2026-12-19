"""MyTIM sensors: session health, latest invoice of each fixed line, credit of each mobile line."""
from __future__ import annotations

from hashlib import sha256

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import CURRENCY_EURO, MATCH_ALL
from homeassistant.core import callback
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import masked
from .coordinator import MyTimCoordinator


def _iso(value):
    return value.isoformat() if value else None


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator: MyTimCoordinator = entry.runtime_data
    async_add_entities([MyTimSessionSensor(coordinator), MyTimLastRefreshSensor(coordinator)])
    known: set[tuple[str, str]] = set()

    @callback
    def add_lines() -> None:
        data = coordinator.data or {}
        new = []
        for kind, cls in (("fixed", MyTimInvoiceSensor), ("mobile", MyTimCreditSensor)):
            for line in data.get(kind, {}):
                if (kind, line) not in known:
                    known.add((kind, line))
                    new.append(cls(coordinator, line))
        if new:
            async_add_entities(new)

    add_lines()
    entry.async_on_unload(coordinator.async_add_listener(add_lines))


class MyTimSessionSensor(CoordinatorEntity[MyTimCoordinator], SensorEntity):
    _attr_name = "MyTIM Sessione"
    _attr_unique_id = "mytim_session"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["attiva", "api_rifiutata", "errore"]
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        status = self.coordinator.data["api_status"]
        if status == 200:
            return "attiva"
        if status in (401, 403):
            return "api_rifiutata"
        return "errore"

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        return {
            "collegata_il": _iso(data["paired_at"]),
            "durata_catena_ore": data["chain_hours"],
            "rinnovi": data["refresh_count"],
            "token_valido_fino": _iso(data["expires_at"]),
            "api_http": data["api_status"],
            "ultimo_errore": data["last_error"],
            "ultimo_errore_il": _iso(data["last_error_at"]),
        }


class MyTimLastRefreshSensor(CoordinatorEntity[MyTimCoordinator], SensorEntity):
    _attr_name = "MyTIM Ultimo rinnovo"
    _attr_unique_id = "mytim_last_refresh"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        return self.coordinator.data["last_refresh_at"]


class _LineSensor(CoordinatorEntity[MyTimCoordinator], SensorEntity):
    _kind: str
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY_EURO

    def __init__(self, coordinator: MyTimCoordinator, line: str) -> None:
        super().__init__(coordinator)
        self._line = line
        digest = sha256(line.encode()).hexdigest()[:12]  # the full number never ends up in the registry
        self._attr_unique_id = f"mytim_{self._kind}_{digest}"

    @property
    def _section(self) -> dict:
        return self.coordinator.data.get(self._kind, {}).get(self._line) or {}

    @property
    def available(self) -> bool:
        return super().available and bool(self._section)


class MyTimInvoiceSensor(_LineSensor):
    _kind = "fixed"
    # The recorder keeps the amount, not invoice numbers, dates or the history list.
    _unrecorded_attributes = frozenset({MATCH_ALL})

    def __init__(self, coordinator: MyTimCoordinator, line: str) -> None:
        super().__init__(coordinator, line)
        self._attr_name = f"MyTIM Ultima fattura {masked(line)}"

    @property
    def native_value(self):
        invoices = self._section.get("invoices") or []
        return invoices[0]["importo"] if invoices else None

    @property
    def extra_state_attributes(self):
        section = self._section
        invoices = section.get("invoices") or []
        latest = invoices[0] if invoices else {}
        archived = set(section.get("archived") or [])
        return {
            "numero": latest.get("numero"),
            "emissione": latest.get("emissione"),
            "scadenza": latest.get("scadenza"),
            "periodo": latest.get("periodo"),
            "stato_pagamento": latest.get("stato"),
            "metodo_pagamento": latest.get("metodo"),
            "fatture_da_pagare": section.get("to_pay"),
            "archiviate": len(archived),
            "storico": [
                {
                    **{key: item.get(key) for key in ("numero", "emissione", "scadenza", "periodo", "importo", "stato")},
                    "anno": item.get("anno"),
                    "pdf_disponibile": bool(item.get("pdf_disponibile")),
                    "archiviata": item.get("numero") in archived,
                }
                for item in invoices[:12]
            ],
            "mytim_metric": "invoices",
            "lettura": section.get("read_status"),
            "letto_il": _iso(section.get("read_at")),
        }


class MyTimCreditSensor(_LineSensor):
    _kind = "mobile"
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: MyTimCoordinator, line: str) -> None:
        super().__init__(coordinator, line)
        self._attr_name = f"MyTIM Credito {masked(line)}"

    @property
    def native_value(self):
        return self._section.get("credit")

    @property
    def extra_state_attributes(self):
        section = self._section
        return {
            "bonus": section.get("bonus"),
            "aggiornato_tim": section.get("updated"),
            "stato_linea": section.get("stato_linea"),
            "mytim_metric": "credit",
            "lettura": section.get("read_status"),
            "letto_il": _iso(section.get("read_at")),
        }
