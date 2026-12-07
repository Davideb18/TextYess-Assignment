"""Application configuration and Gemini pricing table."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]

# Published Gemini Developer API standard pay-as-you-go rates (USD per 1M tokens).
# Cached input uses implicit context caching rates when prefix reuse hits.
MODEL_PRICING_USD_PER_1M: dict[str, dict[str, float]] = {
    "gemini-4-hydrogen": {"input": 1.50, "cached_input": 0.075, "output": 7.50},
    "gemini-4-neon": {"input": 3.00, "cached_input": 0.15, "output": 15.00},
    "gemini-4-carbon": {"input": 4.00, "cached_input": 0.20, "output": 20.00},
    "gemini-3.8-flash": {"input": 0.75, "cached_input": 0.075, "output": 3.75},
    "gemini-3.7-flash": {"input": 0.75, "cached_input": 0.075, "output": 3.75},
    "gemini-3.6-flash": {"input": 0.75, "cached_input": 0.075, "output": 3.75},
    "gemini-3.5-flash": {"input": 0.50, "cached_input": 0.05, "output": 3.00},
    "gemini-3.5-flash-lite": {"input": 0.30, "cached_input": 0.03, "output": 2.50},
    "gemini-2.5-flash": {"input": 0.30, "cached_input": 0.03, "output": 2.50},
    "gemini-decision-1": {"input": 0.10, "cached_input": 0.01, "output": 0.00},
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_brand_model: str = "gemini-3.5-flash-lite"
    gemini_studio_model: str = "gemini-3.5-flash-lite"
    gemini_qa_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = "gemini-4-hydrogen"

    host: str = "127.0.0.1"
    port: int = 8000
    database_path: str = str(BACKEND_ROOT / "data" / "email_agent.db")
    uploads_dir: str = str(BACKEND_ROOT / "data" / "uploads")
    frontend_dist_dir: str = str(PROJECT_ROOT / "frontend" / "dist")

    scrape_timeout_ms: int = 12000
    max_pdf_bytes: int = 15 * 1024 * 1024
    max_image_bytes: int = 10 * 1024 * 1024
    max_html_bytes: int = 2 * 1024 * 1024


settings = Settings()
