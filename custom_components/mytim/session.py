"""Persistent MyTIM session: the rotating refresh token lives only in a private Store."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import Tokens
from .const import DOMAIN, STORAGE_VERSION


def session_store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    """One account per installation: the store is keyed by the domain."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.session", private=True, atomic_writes=True)


def apply_tokens(state: dict[str, Any], tokens: Tokens, *, paired: bool = False) -> dict[str, Any]:
    now = dt_util.utcnow().isoformat()
    state.update(
        refresh_token=tokens.refresh_token,
        access_token=tokens.access_token,
        expires_at=tokens.expires_at.isoformat(),
        last_refresh_at=now,
        refresh_count=0 if paired else state.get("refresh_count", 0) + 1,
        last_error=None,
    )
    if paired:
        state["paired_at"] = now
    return state


def parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None
