"""Local archive of invoice PDFs in the Home Assistant media folder (reachable from the Media browser)."""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

ARCHIVE_DIR = "mytim"


def archive_root(hass: "HomeAssistant") -> Path:
    media = hass.config.media_dirs.get("local") or next(iter(hass.config.media_dirs.values()), None)
    return Path(media or hass.config.path("media")) / ARCHIVE_DIR


def pdf_path(root: Path, line: str, number: str) -> Path:
    """One folder per line, one file per invoice number: different lines never collide."""
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", number)
    return root / f"linea_{line[-4:]}" / f"TIM_{safe}.pdf"


def store_pdf(path: Path, content: bytes) -> bool:
    """Write the PDF atomically; never overwrite an archived file. Returns False if it already existed."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        os.chmod(tmp, 0o600)
        try:
            os.link(tmp, path)  # fails if another writer got there first
        except FileExistsError:
            return False
    finally:
        os.unlink(tmp)
    return True
