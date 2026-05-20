"""Application configuration management using Pydantic BaseSettings.

Loads all runtime parameters from environment variables and .env files.
No hardcoded magic values anywhere in the codebase.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central application settings loaded from environment variables.

    Attributes:
        GROQ_API_KEY: API key for Groq Cloud LLM service.
        GROQ_MODEL: Model identifier used for SQL generation and insights.
        MAX_RETRIES: Maximum number of debug-and-retry cycles per query.
        MAX_RESULT_ROWS: Hard cap on rows returned from SQL execution.
        MAX_UPLOAD_MB: Maximum allowed file upload size in megabytes.
        LOG_LEVEL: Minimum log severity to emit.
    """

    GROQ_API_KEY: str = "gsk_placeholder"
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    MAX_RETRIES: int = 3
    MAX_RESULT_ROWS: int = 1000
    MAX_UPLOAD_MB: int = 50
    LOG_LEVEL: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
    )


# Singleton instance — import this everywhere
settings = Settings()
