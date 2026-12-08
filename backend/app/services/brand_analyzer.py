"""Multimodal Brand Analyzer: fuses DOM telemetry, screenshots, and brand docs via OpenRouter."""

from __future__ import annotations

import asyncio
import base64
import json
import re
import uuid
from typing import Any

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
from app.services.cost_tracker import TokenUsage, usage_from_openrouter
from app.services.documents import ParsedDocument
from app.services.harvester import WebsiteHarvestResult
from app.services.openrouter_client import (
    OpenRouterAPIError,
    OpenRouterClient,
    OpenRouterResponse,
    build_task_cascade,
)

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
  b) Record the disagreement explicitly inside `conflicts` using exact schema paths (`palette.background`, `palette.primary`, `palette.cta_background`, `button_style.border_radius_px`, `typography.base_size_px`, `typography.heading_font`, etc.) with clear `winning_source`, `winning_value`, `overridden_source`, `overridden_value`, and a concise human explanation.
- Respect dark themes faithfully: if the brand storefront is dark-themed (e.g., black or deep charcoal canvas), set `palette.theme_mode = "dark"` and ensure `text_primary` and `cta_text` achieve readable WCAG contrast (>= 4.5:1 for body text).
- Detect the brand's native `voice.primary_language` (ISO-639-1 code such as "en", "it", "fr", "es", "de") and `voice.formality` ("informal_tu", "formal_lei_vous", or "neutral") directly from the storefront's dominant copy (`title`, `meta_description`, `headings`, `paragraphs`, and `website_telemetry.lang` unless contradicted by actual copy or uploaded brand guidelines). Ignore IP-based country/currency selectors or shipping banners (e.g., "Ship to Italy / EUR") when determining brand language.
- LANGUAGE CONSISTENCY: Write ALL descriptive text fields (`brand_summary`, `palette.*.usage_note`, `layout.visual_style_summary`, `voice.persona_summary`, `voice.tone_pillars`, `voice.forbidden_patterns`, `conflicts[].explanation`, `confidence_notes`, and `suggested_prompts`) 100% consistently in the brand's detected `voice.primary_language`—even if an uploaded PDF guideline is in another language. Never mix two languages across summary, bullets, and copy examples.
- Extract authentic `real_copy_examples` verbatim from the brand's copy and concrete `forbidden_patterns` that protect the brand voice (for instance, avoiding spammy exclamation marks or hype urgency on calm editorial/luxury brands).
- Provide 3 realistic, brand-specific `suggested_prompts` (in the brand's primary language) that a marketer for this exact brand would ask in an email studio.
- If the website has very little information and no documents were supplied, mark `confidence_level = "low"`, explain gaps honestly in `confidence_notes`, and set inferred token sources to `"inferred"`.
"""


_LANG_STOPWORDS: dict[str, set[str]] = {
    "en": {
        "the", "and", "with", "for", "from", "that", "this", "our", "your",
        "their", "while", "without", "never", "always", "into", "through",
        "using", "across", "about",
    },
    "it": {
        "il", "gli", "della", "delle", "degli", "dello", "nella", "nelle",
        "nel", "nei", "che", "senza", "nostro", "nostra", "nostri", "nostre",
        "anche", "sempre", "mai", "attraverso", "oppure", "tra",
    },
    "es": {
        "los", "las", "para", "pero", "sin", "nuestro", "nuestra", "nuestros",
        "nuestras", "también", "siempre", "nunca", "desde", "hacia", "mediante",
        "sobre", "aunque", "sus", "tus", "muy", "más", "cada", "todos", "todas",
    },
    "fr": {
        "les", "des", "avec", "pour", "dans", "sans", "notre", "votre", "leurs",
        "toujours", "jamais", "aussi", "mais", "chez", "depuis", "vers", "très",
        "chaque", "tous", "toutes", "une",
    },
    "de": {
        "der", "die", "das", "und", "mit", "für", "von", "aus", "ohne", "unser",
        "unsere", "immer", "nie", "auch", "aber", "durch", "über", "sehr",
        "mehr", "jede", "jeder", "nicht", "eine", "einen",
    },
}
_WORD_RE = re.compile(r"[a-zA-ZÀ-ÿ]+")


def _score_text_languages(text: str) -> dict[str, int]:
    tokens = [w.lower() for w in _WORD_RE.findall(text or "")]
    scores = {lang: sum(1 for tok in tokens if tok in words) for lang, words in _LANG_STOPWORDS.items()}
    if "¡" in text or "¿" in text:
        scores["es"] += 2
    return scores


def detect_language_drift(draft: DesignSystemDraft) -> str | None:
    """Detect mid-JSON language drift where descriptive fields diverge from voice.primary_language."""
    target = (draft.voice.primary_language or "").strip().lower().split("-")[0]
    if target not in _LANG_STOPWORDS:
        return None

    tail_chunks = [
        draft.layout.visual_style_summary,
        draft.voice.persona_summary,
        *draft.voice.tone_pillars,
        *draft.voice.forbidden_patterns,
        *draft.suggested_prompts,
        draft.confidence_notes,
        *(c.explanation for c in draft.conflicts),
    ]
    full_chunks = [draft.brand_summary, *tail_chunks]

    for scope_name, chunks in (("voice/prompts", tail_chunks), ("full profile", full_chunks)):
        text = " ".join(c for c in chunks if c)
        scores = _score_text_languages(text)
        target_score = scores.get(target, 0)
        other_lang, other_score = max(
            ((lang, sc) for lang, sc in scores.items() if lang != target),
            key=lambda kv: kv[1],
        )
        if other_score >= 3 and other_score >= target_score * 2 + 2:
            return (
                f"Language drift in {scope_name}: primary_language='{target}' "
                f"but generated text drifted to '{other_lang}' ({other_score} vs {target_score} hits)."
            )
    return None


def detect_storefront_language_mismatch(
    draft: DesignSystemDraft,
    harvest: WebsiteHarvestResult,
    documents: list[ParsedDocument],
) -> str | None:
    """Catch cases where the model picks the wrong primary_language against clear storefront copy."""
    if any(d.doc_type in ("brand_guideline_pdf", "past_email_html") for d in documents):
        return None

    telemetry = harvest.telemetry or {}
    chunks: list[str] = [
        str(telemetry.get("title") or ""),
        str(telemetry.get("meta_description") or ""),
    ]
    for key in ("headings", "paragraphs"):
        items = telemetry.get(key) or []
        if isinstance(items, list):
            for item in items[:12]:
                if isinstance(item, dict):
                    chunks.append(str(item.get("text") or ""))
                elif isinstance(item, str):
                    chunks.append(item)

    site_text = " ".join(c for c in chunks if c)
    if not site_text.strip():
        return None

    scores = _score_text_languages(site_text)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    site_lang, site_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0
    html_lang = str(telemetry.get("lang") or "").strip().lower().split("-")[0]

    confirmed_by_html = (
        html_lang in _LANG_STOPWORDS
        and site_lang == html_lang
        and site_score >= 2
        and site_score >= second_score * 2
    )
    strong_copy_only = site_score >= 4 and site_score >= second_score * 2 + 2
    if not (confirmed_by_html or strong_copy_only):
        return None

    draft_lang = (draft.voice.primary_language or "").strip().lower().split("-")[0]
    if draft_lang != site_lang:
        return (
            f"Storefront language mismatch: website copy is '{site_lang}' "
            f"(html lang='{html_lang or 'none'}', score={site_score}) "
            f"but model set primary_language='{draft_lang}'."
        )
    return None


def _dereference_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Inline $defs/$ref and strip verbose JSON Schema keywords for compact prompt injection."""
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


def build_compact_json_schema(model_cls: type[BaseModel]) -> dict[str, Any]:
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


def extract_json_object(raw_text: str) -> str:
    """Strip markdown fences and extract the outermost JSON object cleanly."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    if text.startswith("{") and text.endswith("}"):
        return text

    start = text.find("{")
    if start == -1:
        return text

    depth = 0
    in_string = False
    escape = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
        else:
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start : idx + 1]
    return text[start:]


async def synthesize_design_system(
    harvest: WebsiteHarvestResult,
    documents: list[ParsedDocument],
    *,
    client: OpenRouterClient | None = None,
    model: str | None = None,
    on_status: Any = None,
) -> tuple[DesignSystem, TokenUsage]:
    """Run multimodal OpenRouter synthesis and deterministic post-processing into DesignSystem."""
    active_model = model or settings.openrouter_brand_model
    ai = client or OpenRouterClient()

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

    schema = build_compact_json_schema(DesignSystemDraft)
    compact_schema_str = json.dumps(schema, separators=(",", ":"))

    user_parts_base: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "Synthesize the brand's structured Email Design System from the telemetry and attached media below. "
                "Write ALL descriptive fields (brand_summary, layout, voice, conflicts, confidence_notes, suggested_prompts) "
                "strictly in ONE language matching voice.primary_language—never switch languages mid-JSON. "
                "Output ONLY valid JSON matching this JSON schema exactly (no markdown fences, no prose, no extra keys):\n"
                f"SCHEMA={compact_schema_str}\n\n"
                "EVIDENCE="
                + json.dumps(evidence_payload, ensure_ascii=False, separators=(",", ":"))
            ),
        }
    ]

    if harvest.screenshot_b64:
        user_parts_base.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{harvest.screenshot_b64}"},
            }
        )

    for doc in documents:
        if doc.doc_type == "uploaded_image" and doc.image_b64:
            user_parts_base.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{doc.mime_type};base64,{doc.image_b64}"},
                }
            )

    pdf_parts: list[dict[str, Any]] = []
    for doc in documents:
        if doc.doc_type == "brand_guideline_pdf" and doc.raw_bytes:
            pdf_b64 = base64.b64encode(doc.raw_bytes).decode("ascii")
            pdf_parts.append(
                {
                    "type": "file",
                    "file": {
                        "filename": doc.filename,
                        "file_data": f"data:application/pdf;base64,{pdf_b64}",
                    },
                }
            )

    last_error: Exception | None = None
    response: OpenRouterResponse | None = None
    draft: DesignSystemDraft | None = None
    used_model = active_model
    warnings = list(harvest.warnings)

    cascade_models = build_task_cascade("setup", active_model, is_auto=True)
    use_native_pdf = bool(pdf_parts)

    for attempt, (attempt_model, attempt_label) in enumerate(cascade_models):
        per_call_timeout = 35.0 if ("flash-lite" in attempt_model or "haiku" in attempt_model or "luna" in attempt_model) else 48.0
        parts = user_parts_base + (pdf_parts if use_native_pdf else [])
        messages = [
            {"role": "system", "content": BRAND_SYSTEM_INSTRUCTION},
            {"role": "user", "content": parts},
        ]
        # Anthropic rejects OpenAI-style json_object on some routes; prompt + local Pydantic validation handles it cleanly.
        resp_fmt = None if attempt_model.startswith("anthropic/") else {"type": "json_object"}
        plugins = [{"id": "file-parser", "pdf": {"engine": "native"}}] if use_native_pdf else None

        try:
            if attempt > 0 and on_status is not None:
                reason_short = str(last_error or "provider congestion")[:85]
                await on_status(
                    f"Switching to {attempt_label} ({attempt + 1}/{len(cascade_models)}) after: {reason_short}"
                )
            used_model = attempt_model
            response = await ai.chat_completion(
                model=attempt_model,
                messages=messages,
                temperature=0.0,
                max_tokens=8192,
                response_format=resp_fmt,
                reasoning_effort="low",
                plugins=plugins,
                timeout=per_call_timeout,
            )
            raw_json = extract_json_object(response.content)
            candidate = DesignSystemDraft.model_validate_json(raw_json)
            lang_issue = detect_language_drift(candidate) or detect_storefront_language_mismatch(
                candidate, harvest, documents
            )
            if lang_issue:
                if attempt < len(cascade_models) - 1:
                    raise ValueError(lang_issue)
                warnings.append(lang_issue)
            draft = candidate
            used_model = response.model or attempt_model
            break
        except OpenRouterAPIError as exc:
            last_error = exc
            # If a provider rejects inline PDF file blocks (HTTP 400), drop the binary attachment
            # and keep pypdf extracted text already in EVIDENCE for remaining attempts.
            if use_native_pdf and exc.status_code == 400 and any(
                k in str(exc).lower() for k in ("file", "pdf", "plugin", "document")
            ):
                use_native_pdf = False
                warnings.append("PDF binary attachment fell back to extracted text mode.")
            if attempt < len(cascade_models) - 1:
                next_model = cascade_models[attempt + 1][0]
                await asyncio.sleep(0.3 if next_model != attempt_model else 1.0)
            else:
                raise RuntimeError(
                    f"Brand synthesis failed across OpenRouter cascade ({attempt_model}): {exc}"
                ) from exc
        except Exception as exc:
            last_error = exc
            if attempt < len(cascade_models) - 1:
                next_model = cascade_models[attempt + 1][0]
                await asyncio.sleep(0.3 if next_model != attempt_model else 1.0)
            else:
                raise RuntimeError(
                    f"Brand synthesis failed across OpenRouter cascade ({attempt_model}): {exc}"
                ) from exc

    if response is None or draft is None:
        raise RuntimeError(f"Brand synthesis produced no response: {last_error}")

    usage = usage_from_openrouter(response.usage, used_model)

    # Deterministic enrichment & safety guards
    draft.conflicts = enforce_conflict_precedence(draft.conflicts)

    body_contrast = contrast_ratio(draft.palette.text_primary.hex, draft.palette.background.hex)
    cta_contrast = contrast_ratio(draft.palette.cta_text.hex, draft.palette.cta_background.hex)
    if cta_contrast < 4.5:
        fixed_cta_text = next(
            (
                cand
                for cand in (
                    draft.palette.primary.hex,
                    draft.palette.text_primary.hex,
                    pick_readable_text_color(draft.palette.cta_background.hex),
                )
                if contrast_ratio(cand, draft.palette.cta_background.hex) >= 4.5
            ),
            pick_readable_text_color(draft.palette.cta_background.hex),
        )
        warnings.append(
            f"Adjusted CTA text from {draft.palette.cta_text.hex} to {fixed_cta_text} "
            f"for WCAG AA readability on {draft.palette.cta_background.hex}."
        )
        draft.palette.cta_text.hex = normalize_hex(fixed_cta_text)
        cta_contrast = contrast_ratio(draft.palette.cta_text.hex, draft.palette.cta_background.hex)

    if body_contrast < 4.5:
        fixed_body_text = pick_readable_text_color(draft.palette.background.hex)
        warnings.append(
            f"Adjusted body text from {draft.palette.text_primary.hex} to {fixed_body_text} "
            f"for WCAG AA readability on {draft.palette.background.hex} (was {body_contrast}:1)."
        )
        draft.palette.text_primary.hex = normalize_hex(fixed_body_text)
        body_contrast = contrast_ratio(draft.palette.text_primary.hex, draft.palette.background.hex)

    assets: list[BrandAsset] = [doc.asset for doc in documents if doc.asset is not None]
    assets.extend(harvest.assets)

    ds = DesignSystem(
        **draft.model_dump(),
        brand_id=f"brand_{uuid.uuid4().hex[:10]}",
        website_url=harvest.final_url,
        assets=assets[:18],
        navigation_links=harvest.navigation_links[:28],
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
