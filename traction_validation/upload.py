"""File upload handling: size limit, safe names, and extension AND content signature must agree."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

SUPPORTED_EXTENSIONS = {".pdf": "pdf", ".pptx": "pptx", ".ppt": "ppt"}
OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
MAX_FILENAME = 180


class UploadValidationError(ValueError):
    """The uploaded file is not an acceptable pitch deck."""


@dataclass(frozen=True)
class ValidatedFile:
    path: Path
    file_type: str          # pdf | pptx | ppt
    original_name: str
    size_bytes: int


def safe_filename(name: str) -> str:
    """Strip directories and unsafe characters; keep the extension."""
    base = Path((name or "deck").replace("\\", "/")).name
    base = re.sub(r"[^\w.\- ()]+", "_", base).strip(" .") or "deck"
    stem, dot, ext = base.rpartition(".")
    if dot and len(base) > MAX_FILENAME:
        base = stem[: MAX_FILENAME - len(ext) - 1] + "." + ext
    return base[:MAX_FILENAME]


def detect_file_type(path: Path) -> str | None:
    """Identify PDF / PPTX / legacy PPT from content, never from the name."""
    with path.open("rb") as handle:
        head = handle.read(1024)
    if b"%PDF-" in head:
        return "pdf"
    if head.startswith(OLE_SIGNATURE):
        return "ppt"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
        except (zipfile.BadZipFile, OSError):
            return None
        if "[Content_Types].xml" in names and any(n.startswith("ppt/presentation") for n in names):
            return "pptx"
    return None


def validate_upload(path: Path, original_name: str, max_mb: int) -> ValidatedFile:
    if not path.is_file():
        raise UploadValidationError("Uploaded file could not be read.")
    size = path.stat().st_size
    if size == 0:
        raise UploadValidationError("The uploaded file is empty.")
    if size > max_mb * 1024 * 1024:
        raise UploadValidationError(f"File exceeds the {max_mb} MB upload limit.")
    extension = Path(original_name or "").suffix.lower()
    expected = SUPPORTED_EXTENSIONS.get(extension)
    if expected is None:
        raise UploadValidationError(
            f"Unsupported file extension '{extension or '(none)'}'. Upload a PDF, PPT or PPTX pitch deck.")
    detected = detect_file_type(path)
    if detected is None:
        raise UploadValidationError(
            "File content is not a valid PDF or PowerPoint document (it may be corrupted or mislabeled).")
    if detected != expected:
        raise UploadValidationError(
            f"File extension '{extension}' does not match its content ({detected.upper()}). Rename or re-export the file.")
    return ValidatedFile(path=path, file_type=detected, original_name=safe_filename(original_name), size_bytes=size)
