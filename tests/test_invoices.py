"""Invoice archive flow with a fake Home Assistant: NAS root, media fallback, open-archives, no overwrite."""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components.mytim import invoice_archive, invoices  # noqa: E402

LINE = "0423000000"
INVOICES = [
    {"numero": "RE0002", "anno": "2026", "mese": "11", "emissione": "2026-11-16", "pdf_disponibile": True},
    {"numero": "RE0001", "anno": "2026", "mese": "10", "pdf_disponibile": True},
    {"numero": "RE0000", "anno": "2025", "mese": "12", "pdf_disponibile": False},
]


class FakeCoordinator:
    def __init__(self):
        self.data = {"fixed": {LINE: {"invoices": INVOICES}}}
        self.downloads = []

    async def async_invoice_pdf(self, line, invoice):
        self.downloads.append(invoice["numero"])
        return b"%PDF-1.7 " + invoice["numero"].encode()


class FakeHass:
    def __init__(self, config_dir: Path, media: Path, coordinator):
        self.data = {}
        self.config = SimpleNamespace(path=lambda *p: str(config_dir.joinpath(*p)), media_dirs={"local": str(media)})
        entry = SimpleNamespace(runtime_data=coordinator)
        self.config_entries = SimpleNamespace(async_loaded_entries=lambda domain: [entry])

    async def async_add_executor_job(self, func, *args):
        return func(*args)


def setup(tmp_path, nas=False, monkeypatch=None):
    config, media = tmp_path / "config", tmp_path / "media"
    config.mkdir()
    media.mkdir()
    root = None
    if nas:
        share = tmp_path / "share"
        root = share / "HABolletteTIM"
        root.mkdir(parents=True)
        (root / ".ha-invoice-archive").write_text("mytim")
        (config / "archivio_bollette.json").write_text(json.dumps({"mytim": {"root": str(root)}}))
        monkeypatch.setattr(invoice_archive, "_SHARE", share)
    coordinator = FakeCoordinator()
    return FakeHass(config, media, coordinator), coordinator, root


def test_media_fallback_and_no_overwrite(tmp_path):
    hass, coordinator, _ = setup(tmp_path)
    result = asyncio.run(invoices.async_download_missing(hass))
    assert result == {"saved": 2, "present": 0, "errors": 0}
    target = tmp_path / "media" / "mytim" / "2026" / "2026-11-16-bolletta-tim-re0002.pdf"
    assert target.read_bytes().startswith(b"%PDF-")
    again = asyncio.run(invoices.async_download_missing(hass))
    assert again == {"saved": 0, "present": 2, "errors": 0}
    assert coordinator.downloads == ["RE0002", "RE0001"]  # nothing fetched twice


def test_nas_root_and_open_archives(tmp_path, monkeypatch):
    hass, coordinator, root = setup(tmp_path, nas=True, monkeypatch=monkeypatch)
    ref = invoices.find_invoice(hass, "RE0001")
    path, data = asyncio.run(invoices.async_get_pdf(hass, ref))
    assert data is None and path == root.resolve() / "2026" / "RE0001.pdf"
    assert not (tmp_path / "media" / "mytim").exists()
    archived = asyncio.run(invoices.archived_numbers(hass, invoices.invoices_of(hass)))
    assert archived == {"RE0001"}


def test_single_invoice_and_unavailable_pdf(tmp_path):
    hass, coordinator, _ = setup(tmp_path)
    assert asyncio.run(invoices.async_download_missing(hass, "RE0001")) == {"saved": 1, "present": 0, "errors": 0}
    with pytest.raises(invoices.InvoiceError):
        asyncio.run(invoices.async_download_missing(hass, "RE0000"))  # no PDF from TIM
    with pytest.raises(invoices.InvoiceError):
        asyncio.run(invoices.async_get_pdf(hass, invoices.find_invoice(hass, "RE0000")))


def test_broken_nas_never_falls_back_to_media(tmp_path, monkeypatch):
    hass, coordinator, root = setup(tmp_path, nas=True, monkeypatch=monkeypatch)
    (root / ".ha-invoice-archive").unlink()  # share not mounted / wrong share
    with pytest.raises(invoices.InvoiceError):
        asyncio.run(invoices.async_get_pdf(hass, invoices.find_invoice(hass, "RE0002")))
    assert not (tmp_path / "media" / "mytim").exists()
    assert coordinator.downloads == []
