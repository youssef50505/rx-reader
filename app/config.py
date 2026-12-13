"""إعدادات النظام.

كل حاجة بتتقرا من متغيرات البيئة (.env). مفيش أي مفتاح أو سر مكتوب في الكود،
ومفيش أي اعتماد على خدمة خارجية غير الـ providers اللي في القسم 4 من المواصفات.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _str(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def _int(name: str, default: int) -> int:
    raw = _str(name)
    if not raw:
        return default
    try:
        return int(float(raw))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    raw = _str(name).lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _csv(name: str) -> list[str]:
    return [item.strip().lower() for item in _str(name).split(",") if item.strip()]


def _path(name: str, default: str) -> Path:
    """مسار نسبي بيتحسب من جذر المشروع (BASE_DIR) مش من مجلد التشغيل.

    عشان التطبيق يلاقي القاعدة لو اشتغل من أي مكان، زي ما بيتشغل في ويندوز
    من مجلد تاني أو من مجلد الريبو نفسه.
    """
    raw = _str(name) or default
    p = Path(raw)
    return p if p.is_absolute() else (BASE_DIR / p)


@dataclass
class Settings:
    # providers
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    openrouter_api_key: str = ""
    openrouter_models: list[str] = field(default_factory=list)
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    cloudflare_vision_model: str = "moondream3.1-9B-A2B"
    groq_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"

    # providers: قايمة فاضية = كل اللي له مفتاح
    providers: list[str] = field(default_factory=list)

    # المرحلة التانية: اختيار الاسم من مرشحين القاعدة (قابل للفصل عشان يتقاس)
    db_rerank: bool = True

    # behaviour
    prompt_version: str = "reader_v4"
    max_examples: int = 3
    consensus_min: int = 2
    request_timeout_s: int = 60
    total_timeout_s: int = 90
    image_max_mb: int = 10
    image_max_side: int = 1600

    # data and privacy
    meds_db_path: Path = BASE_DIR / "app" / "data" / "medicines.db"
    examples_dir: Path = BASE_DIR / "app" / "data" / "examples"
    cache_dir: Path = BASE_DIR / "cache"
    cache_enabled: bool = True
    cache_ttl_days: int = 30
    sessions_dir: Path = BASE_DIR / "app" / "data" / "sessions"
    # الاحتفاظ: بعد المدة دي الملف بيتشال من الديسك
    session_retention_days: int = 7
    pending_retention_hours: int = 24
    retention_sweep_hours: int = 6
    store_raw: bool = False
    delete_image_after: bool = True

    # local development
    mock_mode: str = "auto"  # auto | on | off
    mock_variant: str = "split"  # agree | split | unreadable

    @property
    def prompt_path(self) -> Path:
        return BASE_DIR / "app" / "prompts" / f"{self.prompt_version}.txt"


def load_settings() -> Settings:
    models = [m.strip() for m in _str("OPENROUTER_MODELS").split(",") if m.strip()]
    return Settings(
        gemini_api_key=_str("GEMINI_API_KEY"),
        gemini_model=_str("GEMINI_MODEL", "gemini-3.8-flash"),
        openrouter_api_key=_str("OPENROUTER_API_KEY"),
        openrouter_models=models or ["nvidia/nemotron-3.5-super-vl:free"],
        cloudflare_account_id=_str("CLOUDFLARE_ACCOUNT_ID"),
        cloudflare_api_token=_str("CLOUDFLARE_API_TOKEN"),
        cloudflare_vision_model=_str("CLOUDFLARE_VISION_MODEL", "moondream3.1-9B-A2B"),
        groq_api_key=_str("GROQ_API_KEY"),
        groq_model=_str("GROQ_MODEL", "qwen/qwen3.8-27b"),
        providers=_csv("PROVIDERS"),
        db_rerank=_bool("DB_RERANK", True),
        prompt_version=_str("PROMPT_VERSION", "reader_v4"),
        max_examples=_int("MAX_EXAMPLES", 3),
        consensus_min=_int("CONSENSUS_MIN", 2),
        request_timeout_s=_int("REQUEST_TIMEOUT_S", 60),
        total_timeout_s=_int("TOTAL_TIMEOUT_S", 90),
        image_max_mb=_int("IMAGE_MAX_MB", 10),
        image_max_side=_int("IMAGE_MAX_SIDE", 1600),
        meds_db_path=_path("MEDS_DB_PATH", "app/data/medicines.db"),
        examples_dir=_path("EXAMPLES_DIR", "app/data/examples"),
        cache_dir=_path("CACHE_DIR", "cache"),
        cache_enabled=_bool("CACHE_ENABLED", True),
        cache_ttl_days=_int("CACHE_TTL_DAYS", 30),
        sessions_dir=_path("SESSIONS_DIR", "app/data/sessions"),
        session_retention_days=_int("SESSION_RETENTION_DAYS", 7),
        pending_retention_hours=_int("PENDING_RETENTION_HOURS", 24),
        retention_sweep_hours=_int("RETENTION_SWEEP_HOURS", 6),
        store_raw=_bool("STORE_RAW", False),
        delete_image_after=_bool("DELETE_IMAGE_AFTER", True),
        mock_mode=_str("MOCK_MODE", "auto").lower(),
        mock_variant=_str("MOCK_VARIANT", "split").lower(),
    )


settings = load_settings()


def read_prompt(version: str | None = None) -> str:
    """الـ prompt بيتقرا من ملفه، ومش بيتكتب جوه أي provider."""
    path = settings.prompt_path if version is None else (
        BASE_DIR / "app" / "prompts" / f"{version}.txt"
    )
    if not path.exists():
        raise FileNotFoundError(f"prompt file not found: {path}")
    return path.read_text(encoding="utf-8")
