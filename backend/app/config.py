"""Application configuration and OpenRouter model pricing table."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]

# Live OpenRouter list rates (USD per 1M tokens) used as fallback when OpenRouter
# does not include exact billed `usage.cost` on a response chunk.
MODEL_PRICING_USD_PER_1M: dict[str, dict[str, float]] = {
    "anthropic/claude-haiku-5.5": {"input": 0.10, "cached_input": 0.010, "output": 0.50},
    "anthropic/claude-sonnet-5.5": {"input": 2.00, "cached_input": 0.100, "output": 10.00},
    "anthropic/claude-opus-5.5": {"input": 4.00, "cached_input": 0.200, "output": 20.00},
    "google/gemini-2.5-flash-lite": {"input": 0.10, "cached_input": 0.010, "output": 0.40},
    "google/gemini-3.1-flash-lite": {"input": 0.25, "cached_input": 0.025, "output": 1.50},
    "google/gemini-3.5-flash-lite": {"input": 0.30, "cached_input": 0.030, "output": 2.50},
    "google/gemini-3.6-flash": {"input": 0.75, "cached_input": 0.075, "output": 3.75},
    "google/gemini-3.7-flash": {"input": 0.75, "cached_input": 0.075, "output": 3.75},
    "google/gemini-3.8-flash": {"input": 0.83, "cached_input": 0.083, "output": 4.12},
    "google/gemini-4-hydrogen": {"input": 1.50, "cached_input": 0.075, "output": 7.50},
    "openai/gpt-6-luna": {"input": 0.10, "cached_input": 0.010, "output": 0.50},
    "openai/gpt-6.1-terra": {"input": 1.00, "cached_input": 0.050, "output": 5.00},
    "openai/gpt-6.2-sol": {"input": 2.00, "cached_input": 0.100, "output": 10.00},
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # Task-specialized default models (multi-provider routing via OpenRouter):
    # - Brand Setup: Gemini 3.5 Flash-Lite (1M ctx, fast multimodal DOM+screenshot+PDF JSON)
    # - Studio Create: Claude Sonnet 5.5 (top editorial copy + clean email-safe HTML craft)
    # - Studio Patch: Claude Haiku 5.5 (ultra-fast 2-4s surgical diffs, 20x cheaper)
    # - Visual Render QA: Gemini 3.5 Flash-Lite (cross-family vision QA auditing Claude emails)
    openrouter_brand_model: str = "google/gemini-3.5-flash-lite"
    openrouter_create_model: str = "anthropic/claude-sonnet-5.5"
    openrouter_patch_model: str = "anthropic/claude-haiku-5.5"
    openrouter_qa_model: str = "google/gemini-3.5-flash-lite"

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
