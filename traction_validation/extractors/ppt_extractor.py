"""Legacy PowerPoint (.ppt): converted to .pptx with LibreOffice, then parsed by `PptxExtractor`."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from traction_validation.extractors.base import BaseExtractor, ExtractionError, Slide
from traction_validation.extractors.pptx_extractor import PptxExtractor

_CANDIDATES = [
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice",
    "/usr/local/bin/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
]


def find_soffice(configured: str | None) -> str | None:
    if configured and Path(configured).exists():
        return configured
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    return next((c for c in _CANDIDATES if Path(c).exists()), None)


class LegacyPptExtractor(BaseExtractor):
    file_type = "ppt"

    def _extract_slides(self, path: Path, warnings: list[str]) -> list[Slide]:
        soffice = find_soffice(self.soffice_path)
        if not soffice:
            raise ExtractionError("Legacy .ppt files require LibreOffice for conversion, which is not installed. "
                                  "Save the deck as .pptx or PDF and upload again.")
        with tempfile.TemporaryDirectory(prefix="tv_ppt_") as workdir:
            try:
                subprocess.run([soffice, "--headless", "--convert-to", "pptx", "--outdir", workdir, str(path)],
                               check=True, capture_output=True, timeout=180)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
                raise ExtractionError("The .ppt file could not be converted; it may be corrupted.") from exc
            converted = next(Path(workdir).glob("*.pptx"), None)
            if converted is None:
                raise ExtractionError("The .ppt conversion produced no output.")
            warnings.append("Legacy .ppt converted to .pptx with LibreOffice before extraction.")
            inner = PptxExtractor(self.max_slides, self.ocr_enabled, self.soffice_path)
            return inner._extract_slides(converted, warnings)
