"""Centralized Gemini client factory and resilient failover cascade helpers.

Disables hidden SDK retries (attempts=1) so our harness owns every retry,
per-hop timeout watchdog, model failover, and live SSE status update.
"""

from __future__ import annotations

import os

from google import genai

from app.config import settings

# Default cascade across independent Gemini capacity pools for high availability under 503/429 spikes.
# gemini-2.5-flash sits immediately after flash-lite as a GA, low-congestion Free-Tier-friendly pool.
DEFAULT_FAILOVER_CHAIN: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
)


def create_fast_genai_client(
    api_key: str | None = None,
    *,
    timeout_ms: int = 45_000,
) -> genai.Client:
    """Build a google-genai Client with zero hidden internal retries and explicit HTTP timeout."""
    key = api_key or settings.gemini_api_key or os.environ.get("GEMINI_API_KEY", "")
    if not key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Set it in .env or export GEMINI_API_KEY before running."
        )
    return genai.Client(
        api_key=key,
        http_options={
            "retry_options": {"attempts": 1},
            "timeout": timeout_ms,
        },
    )


def build_model_cascade(
    primary_model: str,
    *,
    is_auto: bool = True,
) -> list[tuple[str, str]]:
    """Return ordered (model, label) attempts for fast recovery on 503/timeout.

    In auto mode: tries primary twice (fast 1.2s jitter catches brief 503 blips),
    then fails over to independent sibling pools (gemini-3.8-flash -> gemini-4-hydrogen).
    In explicit manual override mode: retries the requested model once, then falls back.
    """
    if not is_auto:
        chain = [
            (primary_model, f"primary ({primary_model})"),
            (primary_model, f"retry ({primary_model})"),
        ]
        if primary_model != settings.gemini_studio_model:
            chain.append((settings.gemini_studio_model, f"fallback ({settings.gemini_studio_model})"))
        return chain

    attempts: list[tuple[str, str]] = [(primary_model, primary_model)]
    for candidate in DEFAULT_FAILOVER_CHAIN:
        if all(m != candidate for m, _ in attempts):
            attempts.append((candidate, f"failover {candidate}"))
    return attempts


def is_transient_demand_error(exc_or_msg: object) -> bool:
    text = str(exc_or_msg).lower()
    return any(
        marker in text
        for marker in (
            "503",
            "429",
            "unavailable",
            "high demand",
            "resource_exhausted",
            "rate limit",
            "timed out",
            "timeout",
            "overloaded",
        )
    )
