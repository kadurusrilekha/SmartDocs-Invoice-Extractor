from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Council Invoice Processing & Verification System"
    environment: str = "development"
    database_url: str = f"sqlite:///{(BACKEND_ROOT / 'storage' / 'invoices.db').as_posix()}"
    upload_dir: str = str(BACKEND_ROOT / "storage" / "uploads")
    max_file_size_mb: int = 15
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    validation_rounding_tolerance: float = 0.02
    default_currency: str = "GBP"

    tesseract_cmd: Optional[str] = None
    enable_windows_ocr_fallback: bool = True

    llm_provider: str = "auto"
    groq_api_key: Optional[str] = None
    llm_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None
    llm_model: Optional[str] = None
    llm_base_url: Optional[str] = None
    llm_timeout_seconds: int = 45

    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_default_model: str = "openai/gpt-oss-120b"
    groq_fallback_models: tuple[str, ...] = (
        "openai/gpt-oss-120b",
        "llama-3.3-70b-versatile",
        "openai/gpt-oss-20b",
        "qwen/qwen3.8-27b",
        "llama-3.1-8b-instant",
    )

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def resolved_database_url(self) -> str:
        url = (self.database_url or "").strip()
        if url.startswith("sqlite:///"):
            raw_path = url.replace("sqlite:///", "", 1)
            if raw_path and raw_path != ":memory:":
                p = Path(raw_path)
                if not p.is_absolute():
                    p = (BACKEND_ROOT / p).resolve()
                return f"sqlite:///{p.as_posix()}"
        return url

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        if not path.is_absolute():
            path = BACKEND_ROOT / path
        return path.resolve()

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def resolve_tesseract_cmd(self) -> Optional[str]:
        """Locate the Tesseract binary if installed on the host."""
        if self.tesseract_cmd and Path(self.tesseract_cmd).is_file():
            return self.tesseract_cmd
        found = shutil.which("tesseract")
        if found:
            return found
        if os.name == "nt":
            candidates = [
                Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
                Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
                Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
            ]
            for candidate in candidates:
                if candidate.is_file():
                    return str(candidate)
        return None

    def resolve_llm_config(self) -> tuple[str, Optional[str], Optional[str], Optional[str]]:
        """
        Determine active LLM provider without exposing secrets.

        Returns:
            (provider, api_key, model, base_url)
            provider is one of: 'groq', 'openai', 'gemini', 'openai_compatible', 'none'
        """
        req = (self.llm_provider or "auto").strip().lower()
        configured_model = (self.llm_model or "").strip() or None
        configured_base_url = (self.llm_base_url or "").strip() or None
        if req == "none":
            return ("none", None, None, None)

        if req == "groq":
            key = (self.groq_api_key or self.llm_api_key or "").strip() or None
            if not key:
                return ("none", None, None, None)
            return ("groq", key, configured_model or self.groq_default_model, configured_base_url or self.groq_base_url)

        if req == "openai":
            key = (self.llm_api_key or self.openai_api_key or "").strip() or None
            if not key:
                return ("none", None, None, None)
            return ("openai", key, configured_model or "gpt-4o-mini", configured_base_url)

        if req == "gemini":
            key = (self.llm_api_key or self.gemini_api_key or "").strip() or None
            if not key:
                return ("none", None, None, None)
            return ("gemini", key, configured_model or "gemini-2.5-flash", None)

        if req == "openai_compatible":
            key = (self.llm_api_key or self.openai_api_key or "").strip() or None
            if not key or not configured_base_url:
                return ("none", None, None, None)
            return ("openai_compatible", key, configured_model or "gpt-4o-mini", configured_base_url)

        # auto detection (Groq is primary when GROQ_API_KEY is configured)
        if self.groq_api_key and self.groq_api_key.strip():
            return (
                "groq",
                self.groq_api_key.strip(),
                configured_model or self.groq_default_model,
                configured_base_url or self.groq_base_url,
            )
        if configured_base_url and (self.llm_api_key or self.openai_api_key):
            key = (self.llm_api_key or self.openai_api_key or "").strip()
            return ("openai_compatible", key, configured_model or "gpt-4o-mini", configured_base_url)
        if self.openai_api_key and self.openai_api_key.strip():
            return ("openai", self.openai_api_key.strip(), configured_model or "gpt-4o-mini", None)
        if self.gemini_api_key and self.gemini_api_key.strip():
            return ("gemini", self.gemini_api_key.strip(), configured_model or "gemini-2.5-flash", None)
        if self.llm_api_key and self.llm_api_key.strip():
            return ("openai", self.llm_api_key.strip(), configured_model or "gpt-4o-mini", configured_base_url)

        return ("none", None, None, None)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    return settings
