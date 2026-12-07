"""Multimodal Brand Analyzer: fuses DOM telemetry, screenshots, and brand docs via Gemini Interactions API."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import uuid
from typing import Any

from google import genai
from pydantic import BaseModel

from app.config import settings
from app.schemas.design_system import (
    SOURCE_PRECEDENCE,
    BrandAsset,
    DesignSystem,
    DesignSystemDraft,
    SourceConflict,
    normalize_hex,
)
from app.services.color_math import contrast_ratio, pick_readable_text_color
from app.services.cost_tracker import TokenUsage, usage_from_sdk
from app.services.documents import ParsedDocument
from app.services.gemini_client import build_model_cascade, create_fast_genai_client
from app.services.harvester import WebsiteHarvestResult

BRAND_SYSTEM_INSTRUCTION = """You are a principal Brand Systems & Email Design Architect.
Your job is to synthesize a structured, production-ready Email Design System from the provided evidence:
1. Deterministic website DOM/CSS computed-style telemetry and viewport screenshot.
2. Optional uploaded brand documents: Brand Guideline PDFs, past HTML marketing emails, and brand/product images.

CRITICAL RULES:
- Never invent HEX codes when exact HEX values exist in the PDF, past HTML email, or DOM computed-style telemetry.
- Follow this strict SOURCE PRECEDENCE hierarchy whenever two sources disagree:
  1. `brand_guideline_pdf` (highest — canonical brand rules; overrides seasonal banners or temporary promos on the live site)
  2. `past_email_html` (channel ground truth for email-safe width, fallback fonts, CTA radius, and footer conventions)
  3. `uploaded_image` (explicitly provided visual reference)
  4. `live_website` (live catalog imagery, current navigation, and default storefront styling)
- WHENEVER two sources meaningfully disagree (for example: primary color, accent color, font family, button radius, or tone rules between a PDF guideline and the live website), you MUST:
  a) Select the value from the higher-precedence source in the Design System token.
  b) Record the disagreement explicitly inside `conflicts` with clear `winning_source`, `winning_value`, `overridden_source`, `overridden_value`, and a concise human explanation.
- Respect dark themes faithfully: if the brand storefront is dark-themed (e.g., black or deep charcoal canvas), set `palette.theme_mode = "dark"` and ensure `text_primary` and `cta_text` achieve readable WCAG contrast (>= 4.5:1 for body text).
- Detect the brand's native `voice.primary_language` (ISO-639-1 code such as "it", "en", "fr", "es", "de") and `voice.formality` ("informal_tu", "formal_lei_vous", or "neutral") directly from the brand's actual copy.
- LANGUAGE CONSISTENCY: Write ALL descriptive text fields (`brand_summary`, `layout.visual_style_summary`, `voice.persona_summary`, `voice.tone_pillars`, `voice.forbidden_patterns`, `confidence_notes`, and `suggested_prompts`) consistently in ONE language: the brand's detected `voice.primary_language` (for example, 100% Italian for Italian brands, 100% English for English brands). Never mix English sentences with Italian bullet points.
- Extract authentic `real_copy_examples` verbatim from the brand's copy and concrete `forbidden_patterns` that protect the brand voice (for instance, avoiding spammy exclamation marks or hype urgency on calm editorial/luxury brands).
- Provide 3 realistic, brand-specific `suggested_prompts` (in the brand's primary language) that a marketer for this exact brand would ask in an email studio.
- If the website has very little information and no documents were supplied, mark `confidence_level = "low"`, explain gaps honestly in `confidence_notes`, and set inferred token sources to `"inferred"`.
"""


def _dereference_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Inline $defs/$ref and strip JSON Schema keywords unsupported by Gemini response_format."""
    defs = schema.get("$defs", {})
    unsupported = {
        "$defs",
        "title",
        "default",
        "additionalProperties",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
    }

    def _walk(node: Any) -> Any:
        if isinstance(node, list):
            return [_walk(item) for item in node]
        if not isinstance(node, dict):
            return node

        if "$ref" in node:
            ref_name = node["$ref"].split("/")[-1]
            target = defs.get(ref_name, {})
            merged = {k: v for k, v in node.items() if k != "$ref"}
            resolved = {**target, **merged}
            return _walk(resolved)

        # Keep Optional[T] as valid JSON Schema 2020-12 (avoid OpenAPI-only 'nullable')
        if "anyOf" in node and isinstance(node["anyOf"], list):
            non_null = [b for b in node["anyOf"] if b != {"type": "null"}]
            if len(non_null) == 1:
                inner = _walk(non_null[0])
                if isinstance(inner, dict) and isinstance(inner.get("type"), str):
                    inner["type"] = [inner["type"], "null"]
                    return inner
                return {"anyOf": [inner, {"type": "null"}]}

        out: dict[str, Any] = {}
        for k, v in node.items():
            if k in unsupported:
                continue
            out[k] = _walk(v)
        return out

    return _walk(schema)


def build_gemini_json_schema(model_cls: type[BaseModel]) -> dict[str, Any]:
    return _dereference_schema(model_cls.model_json_schema())


def enforce_conflict_precedence(conflicts: list[SourceConflict]) -> list[SourceConflict]:
    """Ensure every recorded SourceConflict respects deterministic SOURCE_PRECEDENCE."""
    normalized: list[SourceConflict] = []
    for idx, c in enumerate(conflicts):
        win_rank = SOURCE_PRECEDENCE.get(c.winning_source, 0)
        over_rank = SOURCE_PRECEDENCE.get(c.overridden_source, 0)
        cid = c.conflict_id or f"conflict_{idx + 1}"
        if win_rank >= over_rank:
            normalized.append(c.model_copy(update={"conflict_id": cid}))
        else:
            normalized.append(
                c.model_copy(
                    update={
                        "conflict_id": cid,
                        "winning_source": c.overridden_source,
                        "winning_value": c.overridden_value,
                        "overridden_source": c.winning_source,
                        "overridden_value": c.winning_value,
                        "explanation": (
                            f"Re-ordered by deterministic source precedence "
                            f"({c.overridden_source} > {c.winning_source}). {c.explanation}"
                        ),
                    }
                )
            )
    return normalized


def _strip_json_fences(raw_text: str) -> str:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _get_genai_client(api_key: str | None = None) -> genai.Client:
    return create_fast_genai_client(api_key=api_key, timeout_ms=45_000)


async def synthesize_design_system(
    harvest: WebsiteHarvestResult,
    documents: list[ParsedDocument],
    *,
    client: genai.Client | None = None,
    model: str | None = None,
    on_status: Any = None,
) -> tuple[DesignSystem, TokenUsage]:
    """Run multimodal Gemini synthesis and deterministic post-processing into DesignSystem."""
    active_model = model or settings.gemini_brand_model
    ai = client or _get_genai_client()

    # Build multimodal input blocks
    evidence_payload = {
        "website_url": harvest.final_url,
        "scrape_method": harvest.scrape_method,
        "website_telemetry": harvest.telemetry,
        "website_warnings": harvest.warnings,
        "past_email_documents": [
            {
                "filename": d.filename,
                "styles": d.extracted_styles,
                "copy_excerpt": d.extracted_text[:3000],
            }
            for d in documents
            if d.doc_type == "past_email_html"
        ],
        "pdf_text_excerpts": [
            {
                "filename": d.filename,
                "metadata": d.extracted_styles,
                "text_excerpt": d.extracted_text[:6000],
            }
            for d in documents
            if d.doc_type == "brand_guideline_pdf"
        ],
    }

    schema = build_gemini_json_schema(DesignSystemDraft)
    compact_schema_str = json.dumps(schema, separators=(",", ":"))

    input_blocks: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "Synthesize the brand's structured Email Design System from the telemetry and attached media below. "
                "Output ONLY valid JSON matching this JSON schema exactly (no markdown fences, no extra keys):\n"
                f"SCHEMA={compact_schema_str}\n\n"
                "EVIDENCE="
                + json.dumps(evidence_payload, ensure_ascii=False, separators=(",", ":"))
            ),
        }
    ]

    if harvest.screenshot_b64:
        input_blocks.append(
            {
                "type": "image",
                "data": harvest.screenshot_b64,
                "mime_type": "image/jpeg",
            }
        )

    for doc in documents:
        if doc.doc_type == "uploaded_image" and doc.image_b64:
            input_blocks.append(
                {
                    "type": "image",
                    "data": doc.image_b64,
                    "mime_type": doc.mime_type,
                }
            )

    uploaded_gemini_files: list[str] = []
    temp_paths: list[str] = []

    try:
        # Upload PDFs via Files API so Gemini inspects visual swatches & typography pages too
        for doc in documents:
            if doc.doc_type == "brand_guideline_pdf" and doc.raw_bytes:
                tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                tmp.write(doc.raw_bytes)
                tmp.close()
                temp_paths.append(tmp.name)
                try:
                    uploaded = await asyncio.to_thread(ai.files.upload, file=tmp.name)
                    uploaded_gemini_files.append(uploaded.name)
                    input_blocks.append(
                        {
                            "type": "document",
                            "uri": uploaded.uri,
                            "mime_type": uploaded.mime_type or "application/pdf",
                        }
                    )
                except Exception:
                    # Fallback: PDF text excerpt is already in evidence_payload above
                    harvest.warnings.append(
                        f"Uploaded PDF '{doc.filename}' fell back to extracted text mode."
                    )

        last_error: Exception | None = None
        interaction: Any = None
        draft: DesignSystemDraft | None = None
        used_model = active_model

        # Fast fail-over cascade using JSON mode (avoids 25-40s server-side grammar compilation)
        # while enforcing 100% strict Pydantic validation locally in <1ms.
        cascade_models = build_model_cascade(active_model, is_auto=True)

        for attempt, (attempt_model, attempt_label) in enumerate(cascade_models):
            per_call_timeout = 30.0 if "flash-lite" in attempt_model else 48.0
            try:
                if attempt > 0 and on_status is not None:
                    reason_short = str(last_error or "API congestion")[:85]
                    await on_status(
                        f"Switching to {attempt_label} ({attempt + 1}/{len(cascade_models)}) after: {reason_short}"
                    )
                used_model = attempt_model
                interaction = await asyncio.wait_for(
                    ai.aio.interactions.create(
                        model=attempt_model,
                        system_instruction=BRAND_SYSTEM_INSTRUCTION,
                        input=input_blocks,
                        automatic_continuation=False,
                        response_format={
                            "type": "text",
                            "mime_type": "application/json",
                        },
                        generation_config={
                            "temperature": 0.2,
                            "max_output_tokens": 8192,
                            "thinking_level": "low",
                        },
                        store=False,
                    ),
                    timeout=per_call_timeout,
                )
                raw_json = _strip_json_fences(interaction.output_text or "")
                draft = DesignSystemDraft.model_validate_json(raw_json)
                break
            except Exception as exc:
                last_error = exc
                if attempt < len(cascade_models) - 1:
                    next_model = cascade_models[attempt + 1][0]
                    await asyncio.sleep(0.3 if next_model != attempt_model else 1.0)
                else:
                    raise RuntimeError(
                        f"Gemini brand synthesis failed across cascade ({attempt_model}): {exc}"
                    ) from exc

        if interaction is None or draft is None:
            raise RuntimeError(f"Brand synthesis produced no response: {last_error}")

        usage = usage_from_sdk(getattr(interaction, "usage", None), used_model)
    finally:
        for fname in uploaded_gemini_files:
            try:
                await asyncio.to_thread(ai.files.delete, name=fname)
            except Exception:
                pass
        for path in temp_paths:
            try:
                os.unlink(path)
            except OSError:
                pass

    # Deterministic enrichment & safety guards
    warnings = list(harvest.warnings)
    draft.conflicts = enforce_conflict_precedence(draft.conflicts)

    # Compute exact WCAG contrast and fix unreadable CTA pairs deterministically
    body_contrast = contrast_ratio(draft.palette.text_primary.hex, draft.palette.background.hex)
    cta_contrast = contrast_ratio(draft.palette.cta_text.hex, draft.palette.cta_background.hex)
    if cta_contrast < 3.0:
        fixed_cta_text = pick_readable_text_color(draft.palette.cta_background.hex)
        warnings.append(
            f"Adjusted CTA text from {draft.palette.cta_text.hex} to {fixed_cta_text} "
            f"for WCAG readability on {draft.palette.cta_background.hex}."
        )
        draft.palette.cta_text.hex = normalize_hex(fixed_cta_text)
        cta_contrast = contrast_ratio(draft.palette.cta_text.hex, draft.palette.cta_background.hex)

    if body_contrast < 4.5:
        warnings.append(
            f"Extracted body text ({draft.palette.text_primary.hex}) on background ({draft.palette.background.hex}) "
            f"has contrast ratio {body_contrast}:1 (below WCAG AA 4.5:1); verify in Design System editor."
        )

    # Merge verified assets: uploaded images first (higher intent), then website assets
    assets: list[BrandAsset] = [doc.asset for doc in documents if doc.asset is not None]
    assets.extend(harvest.assets)

    ds = DesignSystem(
        **draft.model_dump(),
        brand_id=f"brand_{uuid.uuid4().hex[:10]}",
        website_url=harvest.final_url,
        assets=assets[:12],
        navigation_links=harvest.navigation_links,
        source_documents=[d.to_summary() for d in documents],
        learned_preferences=[],
        warnings=warnings,
        wcag_body_contrast=body_contrast,
        wcag_cta_contrast=cta_contrast,
        extraction_cost_usd=usage.estimated_cost_usd,
        extraction_tokens=usage.total_tokens,
        extraction_model=used_model,
    )
    return ds, usage
