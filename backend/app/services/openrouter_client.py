"""Async OpenRouter Chat Completions client with strict watchdogs and cross-provider cascades.

Built directly on httpx so there are zero hidden SDK retry loops (300s silent stalls).
Supports streaming content + normalized reasoning deltas, Anthropic ephemeral prompt caching,
inline PDF/image multimodal inputs, and OpenRouter exact billed `usage.cost` telemetry.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from app.config import settings

TaskKind = Literal["setup", "create", "patch", "qa"]

# Cross-provider cascades (Google <-> Anthropic <-> OpenAI) keep latency low,
# budget protected (no expensive frontier models in auto failover), and immune
# to single-vendor 503 spikes.
TASK_FAILOVER_CHAINS: dict[TaskKind, tuple[str, ...]] = {
    "setup": (
        "google/gemini-3.5-flash-lite",
        "anthropic/claude-haiku-5.5",
        "openai/gpt-6-luna",
        "google/gemini-3.7-flash",
    ),
    "create": (
        "anthropic/claude-sonnet-5.5",
        "openai/gpt-6.1-terra",
        "google/gemini-3.7-flash",
        "anthropic/claude-haiku-5.5",
    ),
    "patch": (
        "anthropic/claude-haiku-5.5",
        "google/gemini-3.5-flash-lite",
        "openai/gpt-6-luna",
        "anthropic/claude-sonnet-5.5",
    ),
    "qa": (
        "google/gemini-3.5-flash-lite",
        "anthropic/claude-haiku-5.5",
        "openai/gpt-6-luna",
    ),
}


class OpenRouterAPIError(RuntimeError):
    """Structured error raised on HTTP or mid-stream OpenRouter failures."""

    def __init__(self, message: str, *, status_code: int | None = None, model: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.model = model


@dataclass
class OpenRouterResponse:
    id: str
    model: str
    content: str
    reasoning: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    finish_reason: str | None = None


@dataclass
class OpenRouterStreamEvent:
    kind: Literal["reasoning", "text", "usage", "error", "done"]
    text: str = ""
    usage: dict[str, Any] | None = None
    model: str | None = None
    response_id: str | None = None
    error: str | None = None


def _extract_reasoning_text(delta: dict[str, Any]) -> str:
    """Extract readable reasoning text across OpenRouter providers."""
    direct = delta.get("reasoning")
    if isinstance(direct, str) and direct:
        return direct
    rc = delta.get("reasoning_content")
    if isinstance(rc, str) and rc:
        return rc
    details = delta.get("reasoning_details")
    if isinstance(details, list):
        parts: list[str] = []
        for item in details:
            if not isinstance(item, dict):
                continue
            for key in ("summary", "text"):
                val = item.get(key)
                if isinstance(val, str) and val:
                    parts.append(val)
        return "".join(parts)
    return ""


def _extract_content_text(raw_content: Any) -> str:
    if isinstance(raw_content, str):
        return raw_content
    if isinstance(raw_content, list):
        parts: list[str] = []
        for item in raw_content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts)
    return ""


def _apply_prompt_cache_control(
    messages: list[dict[str, Any]],
    model: str,
) -> list[dict[str, Any]]:
    """Attach Anthropic ephemeral cache breakpoints to static system instructions."""
    if not model.startswith("anthropic/"):
        return messages
    out: list[dict[str, Any]] = []
    for msg in messages:
        if msg.get("role") == "system" and isinstance(msg.get("content"), str):
            out.append(
                {
                    "role": "system",
                    "content": [
                        {
                            "type": "text",
                            "text": msg["content"],
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                }
            )
        else:
            out.append(msg)
    return out


def _parse_error_payload(raw_bytes: bytes, status_code: int) -> str:
    try:
        data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                msg = err.get("message") or str(err)
                meta = err.get("metadata")
                if isinstance(meta, dict) and meta.get("raw"):
                    return f"HTTP {status_code}: {msg} ({str(meta['raw'])[:140]})"
                return f"HTTP {status_code}: {msg}"
            return f"HTTP {status_code}: {str(data)[:200]}"
    except Exception:
        pass
    snippet = raw_bytes.decode("utf-8", errors="replace").strip()[:200]
    return f"HTTP {status_code}: {snippet or 'OpenRouter request failed'}"


class OpenRouterClient:
    """Minimal, transparent async client for OpenRouter /api/v1/chat/completions."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
    ) -> None:
        key = api_key or settings.openrouter_api_key or os.environ.get("OPENROUTER_API_KEY", "")
        if not key:
            raise RuntimeError(
                "OPENROUTER_API_KEY is missing. Set it in .env or export OPENROUTER_API_KEY before running."
            )
        self.api_key = key
        self.base_url = (base_url or settings.openrouter_base_url).rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/textyess/AI-email-agent-assignment",
            "X-Title": "TextYess Brand Email Agent",
        }

    async def chat_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 8192,
        response_format: dict[str, Any] | None = None,
        reasoning_effort: str | None = "low",
        plugins: list[dict[str, Any]] | None = None,
        timeout: float = 40.0,
    ) -> OpenRouterResponse:
        payload: dict[str, Any] = {
            "model": model,
            "messages": _apply_prompt_cache_control(messages, model),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "usage": {"include": True},
        }
        if response_format is not None:
            payload["response_format"] = response_format
        if reasoning_effort is not None:
            payload["reasoning"] = {"effort": reasoning_effort, "exclude": False}
        if plugins:
            payload["plugins"] = plugins

        http_timeout = httpx.Timeout(connect=10.0, read=timeout, write=20.0, pool=10.0)
        async with httpx.AsyncClient(timeout=http_timeout) as client:
            resp = await asyncio.wait_for(
                client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                ),
                timeout=timeout + 2.0,
            )

        if resp.status_code >= 400:
            raise OpenRouterAPIError(
                _parse_error_payload(resp.content, resp.status_code),
                status_code=resp.status_code,
                model=model,
            )

        data = resp.json()
        if isinstance(data, dict) and data.get("error"):
            err = data["error"]
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise OpenRouterAPIError(f"OpenRouter error: {msg}", model=model)

        choices = data.get("choices") or []
        if not choices:
            raise OpenRouterAPIError("OpenRouter returned empty choices.", model=model)

        choice0 = choices[0]
        message = choice0.get("message") or {}
        return OpenRouterResponse(
            id=str(data.get("id") or ""),
            model=str(data.get("model") or model),
            content=_extract_content_text(message.get("content")),
            reasoning=_extract_reasoning_text(message),
            usage=data.get("usage") or {},
            finish_reason=choice0.get("finish_reason"),
        )

    async def stream_chat_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.3,
        max_tokens: int = 10240,
        reasoning_effort: str | None = "low",
        first_event_timeout: float = 20.0,
        idle_chunk_timeout: float = 22.0,
    ) -> AsyncIterator[OpenRouterStreamEvent]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": _apply_prompt_cache_control(messages, model),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
            "usage": {"include": True},
        }
        if reasoning_effort is not None:
            payload["reasoning"] = {"effort": reasoning_effort, "exclude": False}

        http_timeout = httpx.Timeout(
            connect=10.0,
            read=max(first_event_timeout, idle_chunk_timeout) + 5.0,
            write=20.0,
            pool=10.0,
        )

        async with httpx.AsyncClient(timeout=http_timeout) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=payload,
            ) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise OpenRouterAPIError(
                        _parse_error_payload(body, resp.status_code),
                        status_code=resp.status_code,
                        model=model,
                    )

                line_iter = resp.aiter_lines().__aiter__()
                first_token_deadline = time.monotonic() + first_event_timeout
                got_first_payload = False
                resolved_model = model
                response_id: str | None = None

                while True:
                    if not got_first_payload:
                        remaining = first_token_deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError(
                                f"Timed out waiting {first_event_timeout:.0f}s for first token from {model}"
                            )
                        wait_limit = remaining
                    else:
                        wait_limit = idle_chunk_timeout

                    try:
                        raw_line = await asyncio.wait_for(line_iter.__anext__(), timeout=wait_limit)
                    except StopAsyncIteration:
                        return

                    line = raw_line.strip()
                    if not line or line.startswith(":"):
                        # Ignore empty lines and ': OPENROUTER PROCESSING' keepalive comments
                        continue
                    if not line.startswith("data:"):
                        continue

                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        yield OpenRouterStreamEvent(
                            kind="done",
                            model=resolved_model,
                            response_id=response_id,
                        )
                        return

                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    if not isinstance(chunk, dict):
                        continue

                    if chunk.get("id") and not response_id:
                        response_id = str(chunk["id"])
                    if chunk.get("model"):
                        resolved_model = str(chunk["model"])

                    if chunk.get("error"):
                        err = chunk["error"]
                        msg = err.get("message") if isinstance(err, dict) else str(err)
                        yield OpenRouterStreamEvent(kind="error", error=str(msg), model=resolved_model)
                        return

                    choices = chunk.get("choices") or []
                    if choices:
                        delta = choices[0].get("delta") or {}
                        r_text = _extract_reasoning_text(delta)
                        if r_text:
                            got_first_payload = True
                            yield OpenRouterStreamEvent(kind="reasoning", text=r_text, model=resolved_model)
                        c_text = _extract_content_text(delta.get("content"))
                        if c_text:
                            got_first_payload = True
                            yield OpenRouterStreamEvent(kind="text", text=c_text, model=resolved_model)

                    usage = chunk.get("usage")
                    if isinstance(usage, dict) and usage:
                        yield OpenRouterStreamEvent(
                            kind="usage",
                            usage=usage,
                            model=resolved_model,
                            response_id=response_id,
                        )


def build_task_cascade(
    task: TaskKind,
    primary_model: str,
    *,
    is_auto: bool = True,
) -> list[tuple[str, str]]:
    """Return ordered (model, label) attempts across independent OpenRouter providers."""
    if not is_auto:
        chain: list[tuple[str, str]] = [
            (primary_model, f"primary ({primary_model})"),
            (primary_model, f"retry ({primary_model})"),
        ]
        for fallback in TASK_FAILOVER_CHAINS[task]:
            if fallback != primary_model:
                chain.append((fallback, f"failover {fallback}"))
                break
        return chain

    attempts: list[tuple[str, str]] = [(primary_model, primary_model)]
    for candidate in TASK_FAILOVER_CHAINS[task]:
        if all(m != candidate for m, _ in attempts):
            attempts.append((candidate, f"failover {candidate}"))
    return attempts


def is_transient_demand_error(exc_or_msg: object) -> bool:
    text = str(exc_or_msg).lower()
    return any(
        marker in text
        for marker in (
            "503",
            "502",
            "504",
            "429",
            "unavailable",
            "high demand",
            "rate limit",
            "timed out",
            "timeout",
            "overloaded",
            "provider returned error",
        )
    )
