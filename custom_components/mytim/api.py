"""MyTIM OAuth client and portal API (api.tim.it), as used by the MyTIM web portal.

Tokens never appear in logs or exceptions: errors carry only the HTTP status and the OAuth or API error code.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import aiohttp

from .const import API_BASE, CLIENT_ID, TOKEN_URL, USER_AGENT


class MyTimError(Exception):
    """Temporary failure (network, 5xx, unexpected answer)."""


class MyTimAuthError(MyTimError):
    """The refresh token was refused: a new manual login is needed."""


class MyTimApiAuthError(MyTimError):
    """An API refused the access token (401/403)."""


@dataclass
class Tokens:
    access_token: str
    refresh_token: str
    expires_at: datetime


@dataclass
class Line:
    number: str  # full number, prefix included
    kind: str  # "fixed" or "mobile"
    status: str


def _base_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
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
            data={"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": CLIENT_ID},
            headers=_base_headers(),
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


class MyTimApi:
    """Authenticated calls to api.tim.it with the headers the portal sends (CBE)."""

    def __init__(self, session: aiohttp.ClientSession, access_token: str) -> None:
        self._session = session
        self._token = access_token

    def _headers(self, method: str) -> dict[str, str]:
        now = datetime.now()
        headers = _base_headers({
            "Authorization": f"Bearer {self._token}",
            "Channel": "MYTIMWEB",
            "SourceSystem": "WEB",
            "SessionID": str(uuid.uuid4()),
            "BusinessID": str(uuid.uuid4()),
            "TransactionID": str(uuid.uuid4()).upper(),
            "MessageID": str(uuid.uuid4()),
            "InteractionDate-Date": now.strftime("%Y-%m-%d"),
            "InteractionDate-Time": now.strftime("%H:%M:%S.") + f"{now.microsecond // 1000:03d}",
        })
        if method == "POST":
            headers["Content-Type"] = "application/json;charset=UTF-8"
        return headers

    async def _call(self, method: str, path: str, payload: dict | None = None, *, raw: bool = False) -> Any:
        try:
            async with self._session.request(
                method, API_BASE + path, json=payload, headers=self._headers(method),
                timeout=aiohttp.ClientTimeout(total=60),
            ) as resp:
                status = resp.status
                body = await resp.read()
                ctype = resp.headers.get("Content-Type", "")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise MyTimError(f"{_safe(path)}: unreachable ({type(err).__name__})") from None
        if status in (401, 403):
            raise MyTimApiAuthError(f"{_safe(path)}: HTTP {status}")
        if status != 200:
            raise MyTimError(f"{_safe(path)}: HTTP {status}")
        if raw:
            return body, ctype
        try:
            return json.loads(body)
        except ValueError:
            raise MyTimError(f"{_safe(path)}: answer is not JSON") from None

    async def profile_status(self) -> int:
        try:
            await self._call("GET", "/profile/anagrafica")
        except MyTimApiAuthError:
            return 401
        return 200

    async def lines(self) -> list[Line]:
        data = await self._call("GET", "/v6/consistenze")
        result = []
        for sim in data.get("sim") or []:
            number = str(sim.get("msisdn") or "")
            if not number.isdigit():
                continue
            kind = "fixed" if sim.get("type") == "Fisso" or number.startswith("0") else "mobile"
            result.append(Line(number=number, kind=kind, status=str(sim.get("stato") or "")))
        return result

    async def invoices(self, line: str) -> dict[str, Any]:
        data = await self._call("GET", f"/fatture/v2/{line}/LST")
        invoices = [parse_invoice(item) for item in data.get("fattura") or []]
        invoices = [item for item in invoices if item]
        invoices.sort(key=lambda item: item["emissione"] or "", reverse=True)
        return {"invoices": invoices, "to_pay": data.get("numeroFattureDaPagare")}

    async def invoice_pdf(self, line: str, invoice: dict[str, Any]) -> bytes:
        payload = {"anno": invoice["anno"], "mese": invoice["mese"] or "", "numeroFattura": invoice["numero"]}
        if invoice.get("bimestre"):
            payload["bimestre"] = invoice["bimestre"]
        body, ctype = await self._call("POST", f"/downloadFatturaPDF/{line}", payload, raw=True)
        if not body.startswith(b"%PDF-"):
            raise MyTimError(f"invoice PDF: unexpected content ({ctype.split(';')[0] or 'unknown'})")
        return body

    async def credit(self, line: str) -> dict[str, Any]:
        data = await self._call("GET", f"/credito/{line}")
        return {
            "credit": it_number(data.get("credito")),
            "bonus": it_number(data.get("bonus1")),
            "updated": data.get("dataUltimoAggiornamento"),
        }


def _safe(path: str) -> str:
    """API path without line numbers, for logs."""
    return "/".join("{n}" if part.isdigit() and len(part) >= 6 else part for part in path.split("/"))


def it_number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace("€", "").replace(".", "").replace(",", ".").strip())
    except ValueError:
        return None


def it_date(value: Any) -> str | None:
    """'05/11/26' or '05/11/2026' -> ISO date."""
    if not value:
        return None
    for fmt in ("%d/%m/%y", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(value).strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_invoice(item: dict[str, Any]) -> dict[str, Any] | None:
    number = item.get("numeroFattura")
    if not number:
        return None
    return {
        "numero": str(number),
        "nome": item.get("nomeFattura"),
        "anno": str(item.get("annoEmissione") or ""),
        "mese": str(item.get("meseEmissione") or ""),
        "bimestre": item.get("bimestreEmissione") or None,
        "emissione": it_date(item.get("dataEmissione")),
        "scadenza": it_date(item.get("dataScadenza")),
        "periodo": item.get("periodo"),
        "importo": it_number(item.get("importoFattura")),
        "stato": item.get("statoPagamento"),
        "metodo": item.get("metodoDiPagamento"),
        "pdf_disponibile": bool(item.get("downloadPDF")),
    }


def masked(line: str) -> str:
    """Last three digits only: entity names and logs never show the full number."""
    return f"…{line[-3:]}"


__all__ = ["MyTimApi", "MyTimError", "MyTimAuthError", "MyTimApiAuthError", "Line", "Tokens", "refresh",
           "parse_invoice", "it_date", "it_number", "masked"]
