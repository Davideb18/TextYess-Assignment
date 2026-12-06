"""Typed Server-Sent Events (SSE) formatting helpers for Setup and Studio streams."""

from __future__ import annotations

import json
from typing import Any


def format_sse(event: str, data: dict[str, Any]) -> str:
    """Serialize a named SSE frame safe for incremental fetch/ReadableStream parsing."""
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"
