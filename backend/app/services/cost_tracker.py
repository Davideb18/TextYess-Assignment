"""Token usage and real USD cost telemetry for OpenRouter API calls."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.config import MODEL_PRICING_USD_PER_1M


class TokenUsage(BaseModel):
    model: str = "anthropic/claude-sonnet-5.5"
    input_tokens: int = Field(default=0, ge=0)
    cached_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    thought_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)

    def add(self, other: TokenUsage) -> TokenUsage:
        return TokenUsage(
            model=other.model or self.model,
            input_tokens=self.input_tokens + other.input_tokens,
            cached_tokens=self.cached_tokens + other.cached_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            thought_tokens=self.thought_tokens + other.thought_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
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
        model, MODEL_PRICING_USD_PER_1M["anthropic/claude-haiku-5.5"]
    )
    uncached_input = max(0, input_tokens - cached_tokens)
    # In OpenRouter/OpenAI usage payloads, completion_tokens already includes reasoning_tokens
    # unless explicitly separated; callers pass billable_thought=0 when already included.
    billable_output = max(0, output_tokens) + max(0, thought_tokens)
    cost = (
        (uncached_input / 1_000_000) * rates["input"]
        + (max(0, cached_tokens) / 1_000_000) * rates["cached_input"]
        + (billable_output / 1_000_000) * rates["output"]
    )
    return round(cost, 6)


def usage_from_openrouter(raw_usage: Any, model: str) -> TokenUsage:
    """Convert OpenRouter Chat Completions `usage` object into TokenUsage.

    Prefers OpenRouter's exact billed `cost` (returned when `usage: {include: true}`)
    so telemetry reflects real USD spend down to micro-dollars, falling back to the
    pricing table if `cost` is absent.
    """
    if not raw_usage or not isinstance(raw_usage, dict):
        return TokenUsage(model=model)

    input_tokens = int(raw_usage.get("prompt_tokens") or 0)
    output_tokens = int(raw_usage.get("completion_tokens") or 0)
    total_tokens = int(raw_usage.get("total_tokens") or (input_tokens + output_tokens))

    prompt_details = raw_usage.get("prompt_tokens_details") or {}
    cached_tokens = min(
        int(prompt_details.get("cached_tokens") or raw_usage.get("cached_tokens") or 0),
        input_tokens,
    )

    comp_details = raw_usage.get("completion_tokens_details") or {}
    thought_tokens = int(comp_details.get("reasoning_tokens") or 0)

    exact_cost = raw_usage.get("cost")
    if isinstance(exact_cost, (int, float)) and exact_cost >= 0:
        cost_usd = round(float(exact_cost), 6)
    else:
        # OpenAI/OpenRouter `completion_tokens` already includes `reasoning_tokens`.
        cost_usd = compute_cost_usd(
            model=model,
            input_tokens=input_tokens,
            cached_tokens=cached_tokens,
            output_tokens=output_tokens,
            thought_tokens=0,
        )

    return TokenUsage(
        model=model,
        input_tokens=input_tokens,
        cached_tokens=cached_tokens,
        output_tokens=output_tokens,
        thought_tokens=thought_tokens,
        total_tokens=total_tokens,
        estimated_cost_usd=cost_usd,
    )
