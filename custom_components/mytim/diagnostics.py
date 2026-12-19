"""Diagnostics for MyTIM: session health and data shape, never tokens or line numbers."""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import MyTimConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: MyTimConfigEntry) -> dict[str, Any]:
    coordinator = getattr(entry, "runtime_data", None)
    data = (coordinator.data if coordinator else None) or {}
    return {
        "entry": {"version": entry.version},
        "session": {
            key: (value.isoformat() if hasattr(value, "isoformat") else value)
            for key, value in data.items()
            if key in ("paired_at", "last_refresh_at", "expires_at", "refresh_count", "chain_hours",
                       "api_status", "last_error", "last_error_at")
        },
        "last_update_success": getattr(coordinator, "last_update_success", None),
        # Lines are counted, never listed: the line numbers are personal data.
        "fixed_lines": [
            {"invoices": len(section.get("invoices") or []), "read_status": section.get("read_status")}
            for section in (data.get("fixed") or {}).values()
        ],
        "mobile_lines": [
            {"has_credit": section.get("credit") is not None, "read_status": section.get("read_status")}
            for section in (data.get("mobile") or {}).values()
        ],
    }
