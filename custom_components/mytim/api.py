"""MyTIM OAuth client: refresh-token rotation and authenticated API calls.

Tokens never appear in logs or exceptions: errors carry only the HTTP status and the OAuth error code.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import aiohttp

from .const import API_BASE, CLIENT_ID, PROFILE_PATH, TOKEN_URL, USER_AGENT


class MyTimError(Exception):
    """Temporary failure (network, 5xx, unexpected answer)."""


class MyTimAuthError(MyTimError):
    """The refresh token was refused: a new manual login is needed."""


@dataclass
class Tokens:
    access_token: str
    refresh_token: str
    expires_at: datetime


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Origin": "https://mytim.tim.it",
        "Referer": "https://mytim.tim.it/",
        **(extra or {}),
    }


async def refresh(session: aiohttp.ClientSession, refresh_token: str) -> Tokens:
    """Exchange the refresh token for a new pair. TIM rotates both tokens on every call."""
    try:
        async with session.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": CLIENT_ID,
            },
            headers=_headers(),
            timeout=aiohttp.ClientTimeout(total=30),
        ) as resp:
            status = resp.status
            try:
                body = await resp.json(content_type=None)
            except ValueError:
                body = {}
    except (aiohttp.ClientError, TimeoutError) as err:
        raise MyTimError(f"token endpoint unreachable: {type(err).__name__}") from None

    if status in (400, 401) and isinstance(body, dict):
        raise MyTimAuthError(f"refresh refused: HTTP {status} {body.get('error', 'unknown')}")
    if status != 200 or not isinstance(body, dict):
        raise MyTimError(f"token endpoint answered HTTP {status}")
    try:
        return Tokens(
            access_token=body["access_token"],
            refresh_token=body["refresh_token"],
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=int(body["expires_in"])),
        )
    except (KeyError, TypeError, ValueError):
        raise MyTimError(f"unexpected token answer, keys: {sorted(body)}") from None


async def profile_status(session: aiohttp.ClientSession, access_token: str) -> int:
    """Call a light authenticated API and return its HTTP status (200 = session usable)."""
    headers = _headers({
        "Authorization": f"Bearer {access_token}",
        "Channel": "MYTIMWEB",
        "SourceSystem": "WEB",
        "SessionID": str(uuid.uuid4()),
        "BusinessID": str(uuid.uuid4()),
        "TransactionID": str(uuid.uuid4()).upper(),
        "MessageID": str(uuid.uuid4()),
    })
    try:
        async with session.get(
            API_BASE + PROFILE_PATH, headers=headers, timeout=aiohttp.ClientTimeout(total=30)
        ) as resp:
            await resp.read()
            return resp.status
    except (aiohttp.ClientError, TimeoutError) as err:
        raise MyTimError(f"API unreachable: {type(err).__name__}") from None
