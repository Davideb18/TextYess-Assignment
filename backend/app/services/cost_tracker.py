"""Token usage and real USD cost telemetry for Gemini Interactions API calls."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.config import MODEL_PRICING_USD_PER_1M


class TokenUsage(BaseModel):
    model: str = "gemini-4-hydrogen"
    input_tokens: int = Field(default=0, ge=0)
    cached_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    thought_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)

    def add(self, other: TokenUsage) -> TokenUsage:
        combined_input = self.input_tokens + other.input_tokens
        combined_cached = self.cached_tokens + other.cached_tokens
        combined_output = self.output_tokens + other.output_tokens
        combined_thought = self.thought_tokens + other.thought_tokens
        combined_total = self.total_tokens + other.total_tokens
        return TokenUsage(
            model=other.model or self.model,
            input_tokens=combined_input,
            cached_tokens=combined_cached,
            output_tokens=combined_output,
            thought_tokens=combined_thought,
            total_tokens=combined_total,
            estimated_cost_usd=round(self.estimated_cost_usd + other.estimated_cost_usd, 6),
        )


def compute_cost_usd(
    *,
    model: str,
    input_tokens: int,
    cached_tokens: int,
    output_tokens: int,
    thought_tokens: int,
) -> float:
    rates = MODEL_PRICING_USD_PER_1M.get(
        model, MODEL_PRICING_USD_PER_1M["gemini-4-hydrogen"]
    )
    uncached_input = max(0, input_tokens - cached_tokens)
    billable_output = max(0, output_tokens) + max(0, thought_tokens)
    cost = (
        (uncached_input / 1_000_000) * rates["input"]
        + (max(0, cached_tokens) / 1_000_000) * rates["cached_input"]
        + (billable_output / 1_000_000) * rates["output"]
    )
    return round(cost, 6)


def usage_from_sdk(raw_usage: Any, model: str) -> TokenUsage:
    """Convert google-genai Interactions API Usage object into TokenUsage."""
    if raw_usage is None:
        return TokenUsage(model=model)

    def _get(attr: str) -> int:
        val = getattr(raw_usage, attr, None)
        if val is None and isinstance(raw_usage, dict):
            val = raw_usage.get(attr)
        return int(val or 0)

    input_tokens = _get("total_input_tokens")
    cached_tokens = min(_get("total_cached_tokens"), input_tokens)
    output_tokens = _get("total_output_tokens")
    thought_tokens = _get("total_thought_tokens")
    total_tokens = _get("total_tokens") or (input_tokens + output_tokens + thought_tokens)

    # Guard against SDK versions where total_output_tokens already includes thoughts.
    if (
        thought_tokens > 0
        and total_tokens > 0
        and (input_tokens + output_tokens) == total_tokens
        and output_tokens >= thought_tokens
    ):
        billable_output = output_tokens
        billable_thought = 0
    else:
        billable_output = output_tokens
        billable_thought = thought_tokens

    cost = compute_cost_usd(
        model=model,
        input_tokens=input_tokens,
        cached_tokens=cached_tokens,
        output_tokens=billable_output,
        thought_tokens=billable_thought,
    )
    return TokenUsage(
        model=model,
        input_tokens=input_tokens,
        cached_tokens=cached_tokens,
        output_tokens=output_tokens,
        thought_tokens=thought_tokens,
        total_tokens=total_tokens,
        estimated_cost_usd=cost,
    )
