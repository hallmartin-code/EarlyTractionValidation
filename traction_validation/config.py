"""Runtime configuration.

Every setting comes from an environment variable (optionally loaded from a ``.env`` file in the project root).
Secrets are never stored on ``Settings``: the Anthropic SDK reads ``ANTHROPIC_API_KEY`` / ``ANTHROPIC_AUTH_TOKEN``
itself, the email notifier reads ``RESEND_API_KEY`` at send time, and the web password is read from
``TV_APP_PASSWORD`` at startup.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent
ASSETS_DIR = PACKAGE_DIR / "assets"

DEFAULT_EMAIL_TO = ("Info@tencapital.group",)
DEFAULT_EMAIL_FROM = "TEN Capital Traction Validation <traction-validation@tencapital.group>"


def load_dotenv(path: Path = PROJECT_DIR / ".env") -> None:
    """Minimal .env loader. Real environment variables always win."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.split(" #", 1)[0].strip().strip('"').strip("'")
        if key and key not in os.environ and value:
            os.environ[key] = value


def _str(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or default


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _addresses(raw: str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    parsed = tuple(a.strip() for a in (raw or "").split(",") if a.strip())
    return parsed or default


def _email_mode(raw: str | None) -> str:
    value = (raw or "auto").strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return "on"
    if value in {"0", "false", "no", "off"}:
        return "off"
    return "auto"


@dataclass(frozen=True)
class Thresholds:
    """Analyst tolerances used by reconciliation checks. Reported as assumptions in the output."""

    reconcile_clear: float = 0.20      # implied vs claimed within ±20% → CLEAR
    reconcile_red: float = 0.50        # implied/claimed ratio below 1/(1+0.5) or above 1.5 → RED FLAG
    figure_mismatch: float = 0.05      # two figures for the same metric differing by >5% → inconsistency
    mrr_arr_tolerance: float = 0.15    # MRR × 12 vs ARR


@dataclass(frozen=True)
class Settings:
    engine: str = "auto"               # auto | rules | llm
    llm_model: str = "claude-opus-5"
    llm_effort: str = "high"
    llm_max_tokens: int = 32000
    llm_timeout_seconds: float = 600.0
    llm_server_fallbacks: bool = True
    max_upload_mb: int = 50
    max_slides: int = 300
    soffice_path: str | None = None
    ocr_enabled: bool = True
    output_dir: Path = PROJECT_DIR / "output"
    upload_dir: Path = Path(tempfile.gettempdir()) / "traction_validation_uploads"
    keep_uploads: bool = False
    font_dir: Path = ASSETS_DIR / "fonts"
    logo_path: Path = ASSETS_DIR / "TEN_Capital_logo_footer.png"
    log_level: str = "INFO"
    log_file: str | None = None
    app_password: str | None = None
    web_max_concurrent_jobs: int = 2
    report_retention_minutes: int = 120
    thresholds: Thresholds = Thresholds()
    # Email notifications (Resend). Off unless configured, so tests and ad-hoc Settings never send.
    email_mode: str = "off"            # off | auto (send when RESEND_API_KEY is set) | on
    email_to: tuple[str, ...] = DEFAULT_EMAIL_TO
    email_from: str = DEFAULT_EMAIL_FROM
    email_cc: tuple[str, ...] = ()
    email_attach_json: bool = True
    email_timeout_seconds: float = 20.0

    @property
    def llm_credentials_present(self) -> bool:
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))

    @property
    def resend_key_present(self) -> bool:
        return bool(os.environ.get("RESEND_API_KEY", "").strip())

    def email_enabled(self) -> bool:
        return self.email_mode == "on" or (self.email_mode == "auto" and self.resend_key_present)

    def resolved_engine(self) -> str:
        if self.engine == "auto":
            return "llm" if self.llm_credentials_present else "rules"
        return self.engine

    def with_overrides(self, **kwargs) -> "Settings":
        return replace(self, **kwargs)


def get_settings() -> Settings:
    load_dotenv()
    engine = (_str("TV_ENGINE", "auto") or "auto").lower()
    if engine not in {"auto", "rules", "llm"}:
        engine = "auto"
    return Settings(
        engine=engine,
        llm_model=_str("TV_LLM_MODEL", "claude-opus-5"),
        llm_effort=_str("TV_LLM_EFFORT", "high"),
        llm_max_tokens=_int("TV_LLM_MAX_TOKENS", 32000),
        llm_timeout_seconds=_float("TV_LLM_TIMEOUT_SECONDS", 600.0),
        llm_server_fallbacks=_bool("TV_LLM_SERVER_FALLBACKS", True),
        max_upload_mb=_int("TV_MAX_UPLOAD_MB", 50),
        max_slides=_int("TV_MAX_SLIDES", 300),
        soffice_path=_str("TV_SOFFICE_PATH"),
        ocr_enabled=_bool("TV_OCR_ENABLED", True),
        output_dir=Path(_str("TV_OUTPUT_DIR", str(PROJECT_DIR / "output"))),
        upload_dir=Path(_str("TV_UPLOAD_DIR", str(Path(tempfile.gettempdir()) / "traction_validation_uploads"))),
        keep_uploads=_bool("TV_KEEP_UPLOADS", False),
        font_dir=Path(_str("TV_FONT_DIR", str(ASSETS_DIR / "fonts"))),
        log_level=(_str("TV_LOG_LEVEL", "INFO") or "INFO").upper(),
        log_file=_str("TV_LOG_FILE"),
        app_password=_str("TV_APP_PASSWORD"),
        web_max_concurrent_jobs=_int("TV_WEB_MAX_CONCURRENT_JOBS", 2),
        report_retention_minutes=_int("TV_REPORT_RETENTION_MINUTES", 120),
        thresholds=Thresholds(
            reconcile_clear=_float("TV_RECONCILE_CLEAR", 0.20),
            reconcile_red=_float("TV_RECONCILE_RED", 0.50),
        ),
        email_mode=_email_mode(_str("TV_EMAIL_ENABLED")),
        email_to=_addresses(_str("TV_EMAIL_TO"), DEFAULT_EMAIL_TO),
        email_from=_str("TV_EMAIL_FROM", DEFAULT_EMAIL_FROM),
        email_cc=_addresses(_str("TV_EMAIL_CC"), ()),
        email_attach_json=_bool("TV_EMAIL_ATTACH_JSON", True),
        email_timeout_seconds=_float("TV_EMAIL_TIMEOUT_SECONDS", 20.0),
    )
