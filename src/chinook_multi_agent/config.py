"""Application configuration and LLM factory."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: Literal["groq", "google"] = "groq"
    groq_api_key: str = ""
    groq_model_name: str = "llama-3.3-70b-versatile"
    google_api_key: str = ""
    google_model_name: str = "gemini-2.5-flash"

    chinook_db_path: str = "database/Chinook.db"
    docs_dir: str = "docs"

    max_sql_retries: int = 3
    row_approval_threshold: int = 1000
    api_base_url: str = "http://127.0.0.1:8000"

    @property
    def resolved_db_path(self) -> Path:
        path = Path(self.chinook_db_path)
        return path if path.is_absolute() else PROJECT_ROOT / path

    @property
    def resolved_docs_dir(self) -> Path:
        path = Path(self.docs_dir)
        return path if path.is_absolute() else PROJECT_ROOT / path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


def build_llm(
    provider: Literal["groq", "google"] | None = None,
    temperature: float = 0.0,
) -> BaseChatModel:
    """Instantiate the configured chat model (Groq or Google Gemini)."""
    settings = get_settings()
    chosen = provider or settings.llm_provider

    if chosen == "groq":
        from langchain_groq import ChatGroq

        if not settings.groq_api_key:
            raise ValueError("GROQ_API_KEY is not set. Add it to your .env file.")
        return ChatGroq(
            model=settings.groq_model_name,
            api_key=settings.groq_api_key,
            temperature=temperature,
        )

    if chosen == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        if not settings.google_api_key:
            raise ValueError("GOOGLE_API_KEY is not set. Add it to your .env file.")
        return ChatGoogleGenerativeAI(
            model=settings.google_model_name,
            google_api_key=settings.google_api_key,
            temperature=temperature,
        )

    raise ValueError(f"Unsupported LLM provider: {chosen}")
