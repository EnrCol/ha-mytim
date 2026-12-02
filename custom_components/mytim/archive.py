"""Copy downloaded MyTIM PDFs to the configured test NAS share."""
import os
import re
import shutil
import tempfile
from pathlib import Path

NAS = Path("/share/HA_Bollette_Test")
PDF_NAME = re.compile(r"TIM_[A-Za-z0-9_-]{4,31}\.pdf")


def archive_pdf(source_directory, name):
    if not PDF_NAME.fullmatch(name):
        return "invalid"
    if not NAS.is_mount():
        return "nas_unavailable"
    folder = NAS / "MyTIM"
    destination = folder / name
    if destination.is_file():
        return "archived"
    source = Path(source_directory) / name
    try:
        folder.mkdir(exist_ok=True)
        with source.open("rb") as contents:
            if contents.read(5) != b"%PDF-":
                return "invalid"
            contents.seek(0)
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as pending:
                pending_path = Path(pending.name)
                try:
                    shutil.copyfileobj(contents, pending)
                    pending.flush()
                    os.fsync(pending.fileno())
                    pending.close()
                    pending_path.replace(destination)
                finally:
                    pending_path.unlink(missing_ok=True)
    except OSError:
        return "archive_error"
    return "archived"
