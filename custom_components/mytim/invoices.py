"""MyTIM invoice PDFs: NAS archive (archivio_bollette.json) or Home Assistant media folder.

Opening an invoice from the card archives it; the download_invoices action archives every missing PDF.
Files are never overwritten.
"""
from __future__ import annotations

import asyncio
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .invoice_archive import InvoiceArchive, InvoiceArchiveUnavailable, load_invoice_archive

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

DOMAIN = "mytim"
ARCHIVE_DIR = "mytim"
DATA_LOCK = f"{DOMAIN}_invoice_lock"
NUMBER_RE = re.compile(r"[A-Za-z0-9_-]{1,40}")


class InvoiceError(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class InvoiceRef:
    line: str
    invoice: dict[str, Any]

    @property
    def number(self) -> str:
        return self.invoice["numero"]

    @property
    def relative(self) -> str:
        """Same naming as the existing NAS folder: ANNO/AAAA-MM-GG-bolletta-tim-<numero>.pdf."""
        issued = self.invoice.get("emissione") or ""
        year = self.invoice.get("anno") or issued[:4] or "senza-anno"
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", issued):
            return f"{year}/{issued}-bolletta-tim-{self.number.lower()}.pdf"
        return f"{year}/{self.number}.pdf"


def media_root(hass: "HomeAssistant") -> Path:
    media = hass.config.media_dirs.get("local") or next(iter(hass.config.media_dirs.values()), None)
    return Path(media or hass.config.path("media")) / ARCHIVE_DIR


async def nas_archive(hass: "HomeAssistant") -> InvoiceArchive | None:
    try:
        config = Path(hass.config.path("archivio_bollette.json"))
        return await hass.async_add_executor_job(load_invoice_archive, config, DOMAIN)
    except InvoiceArchiveUnavailable as err:
        raise InvoiceError("storage", str(err)) from None


def _safe_path(root: Path, relative: str) -> Path:
    path = root / relative
    if not path.resolve().is_relative_to(root.resolve()):
        raise InvoiceError("bad_path", "Percorso PDF non valido")
    return path


def resolve(root: Path, archive: InvoiceArchive | None, relative: str) -> Path:
    """Archive file name for an invoice (the NAS index maps files renamed by hand)."""
    if archive is not None:
        try:
            return archive.filename(relative)
        except InvoiceArchiveUnavailable as err:
            raise InvoiceError("storage", str(err)) from None
    return _safe_path(root, relative)


def existing_file(path: Path) -> Path | None:
    return path if path.is_file() and path.stat().st_size > 0 else None


def store_pdf(path: Path, data: bytes) -> bool:
    """Write atomically and never overwrite: returns False if another copy is already there."""
    if not data.startswith(b"%PDF-"):
        raise InvoiceError("not_pdf", "Il documento ricevuto non è un PDF")
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".mytim-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        try:
            os.link(temporary, path)
        except FileExistsError:
            return False
        except OSError:
            # Network shares without hard links: exclusive create on the final name.
            try:
                fd2 = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            except FileExistsError:
                return False
            with os.fdopen(fd2, "wb") as handle:
                handle.write(data)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return True


def invoices_of(hass: "HomeAssistant") -> list[InvoiceRef]:
    refs = []
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        coordinator = getattr(entry, "runtime_data", None)
        for line, section in ((coordinator.data or {}).get("fixed") or {}).items() if coordinator else ():
            refs.extend(InvoiceRef(line, item) for item in section.get("invoices") or [])
    return refs


def find_invoice(hass: "HomeAssistant", number: str) -> InvoiceRef | None:
    return next((ref for ref in invoices_of(hass) if ref.number == number), None)


def _coordinator(hass: "HomeAssistant"):
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


async def archived_numbers(hass: "HomeAssistant", refs: list[InvoiceRef]) -> set[str]:
    try:
        archive = await nas_archive(hass)
    except InvoiceError:
        return set()
    root = archive.root if archive else media_root(hass)

    def _check() -> set[str]:
        found = set()
        for ref in refs:
            try:
                if existing_file(resolve(root, archive, ref.relative)):
                    found.add(ref.number)
            except (InvoiceError, OSError):
                continue
        return found

    return await hass.async_add_executor_job(_check)


async def async_get_pdf(hass: "HomeAssistant", ref: InvoiceRef) -> tuple[Path | None, bytes | None]:
    """Archived copy if present, otherwise fetch it from TIM and archive it.

    Without a NAS archive, a media folder that cannot be written still returns the bytes for this request.
    """
    archive = await nas_archive(hass)
    root = archive.root if archive else media_root(hass)
    path = await hass.async_add_executor_job(resolve, root, archive, ref.relative)
    if found := await hass.async_add_executor_job(existing_file, path):
        return found, None
    async with hass.data.setdefault(DATA_LOCK, asyncio.Lock()):
        if found := await hass.async_add_executor_job(existing_file, path):
            return found, None
        coordinator = _coordinator(hass)
        if coordinator is None:
            raise InvoiceError("unavailable", "MyTIM non è caricato")
        if not ref.invoice.get("pdf_disponibile"):
            raise InvoiceError("not_found", "TIM non rende disponibile il PDF di questa fattura")
        data = await coordinator.async_invoice_pdf(ref.line, ref.invoice)
        try:
            await hass.async_add_executor_job(store_pdf, path, data)
        except OSError:
            if archive:
                raise InvoiceError("storage", "Impossibile scrivere il PDF nell'archivio NAS") from None
            return None, data
        found = await hass.async_add_executor_job(existing_file, path)
        return (found, None) if found else (None, data)


async def async_download_missing(hass: "HomeAssistant", number: str | None = None) -> dict[str, int]:
    refs = [ref for ref in invoices_of(hass) if ref.invoice.get("pdf_disponibile")]
    if number is not None:
        refs = [ref for ref in refs if ref.number == number]
        if not refs:
            raise InvoiceError("not_found", "Fattura non trovata o senza PDF")
    result = {"saved": 0, "present": 0, "errors": 0}
    already = await archived_numbers(hass, refs)
    for ref in refs:
        if ref.number in already:
            result["present"] += 1
            continue
        try:
            path, data = await async_get_pdf(hass, ref)
        except InvoiceError:
            result["errors"] += 1
            continue
        if path is None and data is not None:
            result["errors"] += 1  # fetched but not stored
        else:
            result["saved"] += 1
    return result
