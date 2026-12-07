"""Streaming Studio Agent harness: block-by-block creation, surgical edits, reasoning, and learning loop."""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Literal

from google import genai

from app.config import settings
from app.db import Database
from app.schemas.design_system import DesignSystem, LearnedPreference
from app.schemas.email_document import (
    BlockReasoning,
    ChatMessage,
    EmailBlock,
    EmailDocument,
    EmailEnvelope,
    TurnTrace,
)
from app.services.cost_tracker import TokenUsage, usage_from_sdk
from app.services.email_compiler import compile_email_document
from app.services.stream_protocol import IncrementalOpParser


def build_brand_system_instruction(ds: DesignSystem) -> str:
    """Build deterministic, prefix-cache-friendly system instruction for a brand."""
    compact_brand = {
        "brand_name": ds.brand_name,
        "website_url": ds.website_url,
        "tagline": ds.tagline,
        "brand_summary": ds.brand_summary,
        "palette": {
            "theme_mode": ds.palette.theme_mode,
            "background": ds.palette.background.hex,
            "surface": ds.palette.surface.hex,
            "primary": ds.palette.primary.hex,
            "secondary": ds.palette.secondary.hex,
            "accent": ds.palette.accent.hex,
            "text_primary": ds.palette.text_primary.hex,
            "text_muted": ds.palette.text_muted.hex,
            "cta_background": ds.palette.cta_background.hex,
            "cta_text": ds.palette.cta_text.hex,
            "border": ds.palette.border.hex,
        },
        "typography": {
            "heading_font": ds.typography.heading_font,
            "body_font": ds.typography.body_font,
            "email_safe_heading_stack": ds.typography.email_safe_heading_stack,
            "email_safe_body_stack": ds.typography.email_safe_body_stack,
            "heading_weight": ds.typography.heading_weight,
            "heading_case": ds.typography.heading_case,
            "base_size_px": ds.typography.base_size_px,
            "line_height": ds.typography.line_height,
        },
        "button_style": ds.button_style.model_dump(),
        "layout": ds.layout.model_dump(),
        "voice": ds.voice.model_dump(),
        "verified_assets": [
            {"asset_id": a.asset_id, "role": a.role, "url": a.url, "alt": a.alt_text}
            for a in ds.assets[:10]
        ],
        "navigation_links": ds.navigation_links[:6],
        "learned_preferences": [
            {"category": p.category, "rule": p.rule} for p in ds.learned_preferences
        ],
    }

    return f"""You are an autonomous e-commerce Email Designer & Copywriter Agent operating strictly within the brand's Design System.

BRAND DESIGN SYSTEM (SINGLE SOURCE OF TRUTH):
{json.dumps(compact_brand, ensure_ascii=False, indent=2)}

OUTPUT PROTOCOL — STRICT JSON LINES (NDJSON):
Emit a sequence of standalone top-level JSON objects (one operation per JSON object, NO markdown fences, NO surrounding wrapper array, NO commentary outside JSON objects).
Each JSON object MUST have an `"op"` field from this exact set:

1. Envelope (Subject line & preheader — emit FIRST on new emails or whenever subject/preheader changes):
{{
  "op": "set_envelope",
  "subject_line": "...",
  "preheader_text": "...",
  "from_name_suggestion": "{ds.brand_name}",
  "reasoning": "Concrete explanation of why this subject line and preheader fit the campaign and brand voice.",
  "design_rules_applied": ["voice.primary_language", "voice.exclamation_policy", ...]
}}

2. Upsert Email Block (create a new section or surgically replace an existing block_id):
{{
  "op": "upsert_block",
  "block_id": "header-brand",
  "block_type": "header|hero|body_copy|offer_banner|product_grid|feature_list|testimonial|cta_band|divider|footer",
  "label": "Human Section Label (e.g. Hero Banner)",
  "insert_after": null,
  "html_fragment": "<table role=\\"presentation\\" width=\\"100%\\" cellpadding=\\"0\\" cellspacing=\\"0\\" border=\\"0\\">...</table>",
  "reasoning": {{
    "why_visual": "Why these exact HEX colors, font stack, border radius, and spacing match the Design System.",
    "why_copy": "Why this headline, body copy, and CTA wording obey brand voice and the user's request.",
    "tokens_used": ["palette.primary (#...)", "typography.heading_font", "button_style.border_radius_px"],
    "brand_citations": ["Exact Design System rule or learned preference applied"]
  }}
}}

3. Remove Email Block (only in patch mode when user asks to remove a section):
{{
  "op": "remove_block",
  "block_id": "existing-block-id"
}}

4. Brand Conflict Note (emit ONLY when the user prompt conflicts with a brand guideline — e.g. asking for aggressive flash-sale hype or off-brand colors on a luxury/minimal brand):
{{
  "op": "brand_conflict_note",
  "note": "Clear explanation of how you honored the user's factual campaign goal while protecting brand aesthetic/voice rules (or noting an explicit override)."
}}

5. Learn Preference (emit ONLY when the user states a reusable preference for future emails, such as "Never use emojis in subject lines", "Keep CTAs under 3 words", or "Always address customers formally" — NEVER for one-off campaign facts like "make it 30%"):
{{
  "op": "learn_preference",
  "category": "copy|visual|structure|subject|cta",
  "rule": "Concise imperative rule to enforce on all future emails for this brand."
}}

6. Assistant Chat Reply (ALWAYS emit LAST):
{{
  "op": "assistant_message",
  "text": "Concise, helpful summary of what you built or changed, written in the same language as the user's message."
}}

STRICT DESIGN & EMAIL HTML ENGINEERING RULES:
- HTML MUST be email-client-safe: use nested `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">`, `<tr>`, `<td>`, and 100% inline `style="..."` CSS. Never use CSS Grid, Flexbox for structural columns, `<script>`, or external CSS classes. For 2-column layouts, use `<td class="stack-col" width="50%" valign="top">`.
- Obey `palette.theme_mode` faithfully (especially dark themes!): ensure every text color achieves strong WCAG contrast (>= 4.5:1) against its cell background.
- Every CTA button MUST use a bulletproof padded link inside a colored `<td>` matching `palette.cta_background`, `palette.cta_text`, and `button_style.border_radius_px` / `text_transform`.
- NEVER invent or hallucinate image URLs! You may ONLY use `<img src="...">` URLs verbatim from `verified_assets` above. If no relevant image exists in `verified_assets`, build a crisp editorial typographic / colored surface block instead of using an `<img>`.
- Use real URLs from `navigation_links` or `website_url` on links, and include a clean unsubscribe footer block (`footer`) matching the brand's language.
- Default email copy language MUST match `voice.primary_language` and `voice.formality` unless the user explicitly asks to write the email in a different language.
- Obey every rule in `learned_preferences` automatically.
- CONFLICT POLICY: Always honor the merchant's factual campaign details (discount %, dates, product focus), while enforcing brand palette, typography, and `voice.forbidden_patterns` unless the user explicitly insists on overriding the brand visual rule. When balancing a conflict, emit `brand_conflict_note`.
- VISUAL EFFECTS & GRADIENTS: When the user asks for a visual effect such as a background gradient, tint, or highlight, place the `background-color` fallback BEFORE `background-image: linear-gradient(...)` directly on the target `<td>` (and outer `<table>`), and use unmistakably visible color stops (incorporating `palette.primary`, `palette.accent`, or stops with clear luminance contrast—never near-identical dark shades like `#111` to `#060`).
- EXPLICIT USER URLS: If the user explicitly asks to point a CTA or link to a specific `https://...` URL, apply that exact URL verbatim on the matching `<a>` tag.
- Keep each block's HTML clean, compact, and free of HTML comments or redundant nested wrapper tables so streaming stays fast and emails remain well under Gmail's 102KB clip limit.
- Always place `"block_id"`, `"block_type"`, and `"label"` BEFORE `"html_fragment"` inside every `upsert_block` object so the UI can stream live section status immediately.
"""


def _build_turn_prompt(
    user_message: str,
    mode: Literal["create", "patch"],
    current_doc: EmailDocument | None,
    history: list[ChatMessage],
    target_block_id: str | None = None,
    target_block_ids: list[str] | None = None,
) -> str:
    recent_turns = [
        {"role": m.role, "content": m.content[:600]}
        for m in history[-6:]
    ]

    if mode == "create" or current_doc is None:
        return (
            f"MODE: CREATE NEW EMAIL\n"
            f"Build a complete, polished, send-ready marketing email (typically 5-6 well-structured blocks: "
            f"header, hero, offer/body highlight, optional product/feature showcase, CTA or trust band, footer).\n"
            f"Stream `set_envelope` first, then each `upsert_block` in visual top-to-bottom order, then `assistant_message`.\n\n"
            f"RECENT CONVERSATION:\n{json.dumps(recent_turns, ensure_ascii=False)}\n\n"
            f"USER REQUEST:\n{user_message}"
        )

    existing_blocks_payload = [
        {
            "block_id": b.block_id,
            "block_type": b.block_type,
            "label": b.label,
            "html_fragment": b.html_fragment,
        }
        for b in current_doc.blocks
    ]

    targets: list[str] = list(target_block_ids or [])
    if target_block_id and target_block_id not in targets:
        targets.append(target_block_id)

    scope_lock = ""
    if targets:
        wants_envelope = "__envelope__" in targets
        block_targets = [t for t in targets if t != "__envelope__"]
        if wants_envelope and not block_targets:
            scope_lock = (
                "TARGET LOCK: The user explicitly selected ONLY the Subject Line & Preheader (`set_envelope`). "
                "Emit ONLY `set_envelope` and `assistant_message` (do NOT modify any email body blocks unless explicitly asked).\n\n"
            )
        elif block_targets and not wants_envelope:
            ids_str = ", ".join(f"`{bid}`" for bid in block_targets)
            scope_lock = (
                f"TARGET LOCK: The user explicitly selected ONLY block_id(s): {ids_str}. "
                f"Emit ONLY `upsert_block` for those exact block_id(s) (preserving each block_id verbatim) and `assistant_message`. "
                f"Do NOT alter any other blocks or the subject line unless explicitly requested.\n\n"
            )
        else:
            ids_str = ", ".join(f"`{bid}`" for bid in block_targets)
            scope_lock = (
                f"TARGET LOCK: The user explicitly selected Subject Line (`set_envelope`) AND block_id(s): {ids_str}. "
                f"Emit ONLY `set_envelope`, `upsert_block` for those exact block_id(s), and `assistant_message`.\n\n"
            )

    return (
        f"MODE: SURGICAL PATCH ON EXISTING EMAIL (version v{current_doc.version})\n"
        f"{scope_lock}"
        f"CRITICAL: The user is watching the live preview. DO NOT regenerate untouched blocks!\n"
        f"Emit ONLY `set_envelope` (if subject/preheader should change), `upsert_block` (ONLY for the exact block_id(s) "
        f"that need editing or inserting), `remove_block` (if deleting a section), optional `brand_conflict_note` / "
        f"`learn_preference`, and final `assistant_message`.\n"
        f"Preserve existing `block_id` strings verbatim when updating an existing section so changes land in-place.\n\n"
        f"CURRENT ENVELOPE:\n{current_doc.envelope.model_dump_json()}\n\n"
        f"CURRENT BLOCKS (ordered):\n{json.dumps(existing_blocks_payload, ensure_ascii=False)}\n\n"
        f"RECENT CONVERSATION:\n{json.dumps(recent_turns, ensure_ascii=False)}\n\n"
        f"USER FOLLOW-UP REQUEST:\n{user_message}"
    )


def _extract_thought_delta_text(delta: Any) -> str:
    content = getattr(delta, "content", None)
    if content is None and isinstance(delta, dict):
        content = delta.get("content")
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    text = getattr(content, "text", None)
    if text is None and isinstance(content, dict):
        text = content.get("text")
    return str(text or "")


def _apply_upsert_block(
    blocks: list[EmailBlock],
    op: dict[str, Any],
) -> tuple[list[EmailBlock], EmailBlock, str]:
    block_id = str(op.get("block_id") or f"block-{uuid.uuid4().hex[:6]}").strip()
    raw_type = str(op.get("block_type") or "body_copy").strip()
    valid_types = {
        "header",
        "hero",
        "body_copy",
        "offer_banner",
        "product_grid",
        "feature_list",
        "testimonial",
        "cta_band",
        "divider",
        "footer",
    }
    block_type = raw_type if raw_type in valid_types else "body_copy"
    label = str(op.get("label") or block_id.replace("-", " ").title()).strip()
    html_fragment = str(op.get("html_fragment") or "").strip()

    raw_reasoning = op.get("reasoning") or {}
    if isinstance(raw_reasoning, dict):
        reasoning = BlockReasoning(
            why_visual=str(raw_reasoning.get("why_visual") or ""),
            why_copy=str(raw_reasoning.get("why_copy") or ""),
            tokens_used=[str(t) for t in (raw_reasoning.get("tokens_used") or [])],
            brand_citations=[str(c) for c in (raw_reasoning.get("brand_citations") or [])],
        )
    else:
        reasoning = BlockReasoning(why_copy=str(raw_reasoning))

    new_block = EmailBlock(
        block_id=block_id,
        block_type=block_type,  # type: ignore[arg-type]
        label=label,
        html_fragment=html_fragment,
        reasoning=reasoning,
    )

    updated = list(blocks)
    existing_idx = next((i for i, b in enumerate(updated) if b.block_id == block_id), None)
    if existing_idx is not None:
        updated[existing_idx] = new_block
        return updated, new_block, "updated"

    insert_after = op.get("insert_after")
    if insert_after:
        after_idx = next((i for i, b in enumerate(updated) if b.block_id == str(insert_after)), None)
        if after_idx is not None:
            updated.insert(after_idx + 1, new_block)
            return updated, new_block, "inserted"

    # Keep footer last if inserting a new non-footer block without explicit insert_after
    if block_type != "footer" and updated and updated[-1].block_type == "footer":
        updated.insert(len(updated) - 1, new_block)
        return updated, new_block, "inserted"

    updated.append(new_block)
    return updated, new_block, "inserted"


async def stream_studio_turn(
    *,
    db: Database,
    session_id: str,
    user_message: str,
    model_override: str | None = None,
    target_block_id: str | None = None,
    target_block_ids: list[str] | None = None,
    client: genai.Client | None = None,
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Stream a single Studio conversation turn as typed (event_name, payload) tuples."""
    start_ts = time.perf_counter()

    merged_targets: list[str] = list(target_block_ids or [])
    if target_block_id and target_block_id not in merged_targets:
        merged_targets.append(target_block_id)

    session = db.get_session(session_id)
    if not session:
        yield ("error", {"message": f"Session '{session_id}' not found."})
        return

    ds = db.get_brand(session.brand_id)
    if not ds:
        yield ("error", {"message": f"Brand '{session.brand_id}' not found."})
        return

    history = db.list_messages(session_id)
    current_doc = db.get_email_version(session_id)
    mode: Literal["create", "patch"] = "create" if current_doc is None else "patch"
    active_model = (
        settings.gemini_studio_model
        if not model_override or model_override == "auto"
        else model_override
    )

    # Persist user turn immediately
    user_msg = db.add_message(session_id, "user", user_message)
    if len(history) == 0:
        short_title = user_message.strip()[:56]
        db.update_session_meta(session_id, title=short_title or "Email Campaign")

    yield (
        "turn.started",
        {
            "session_id": session_id,
            "user_message_id": user_msg.id,
            "mode": mode,
            "model": active_model,
            "base_version": current_doc.version if current_doc else 0,
            "target_block_ids": merged_targets,
        },
    )

    key = settings.gemini_api_key or os.environ.get("GEMINI_API_KEY", "")
    if client is None and not key:
        yield (
            "error",
            {"message": "GEMINI_API_KEY is not configured. Set it in .env and restart."},
        )
        return
    ai = client or genai.Client(api_key=key)

    system_instruction = build_brand_system_instruction(ds)
    turn_prompt = _build_turn_prompt(
        user_message, mode, current_doc, history, target_block_ids=merged_targets or None
    )

    working_envelope = (
        current_doc.envelope.model_copy(deep=True)
        if current_doc
        else EmailEnvelope(
            subject_line=f"{ds.brand_name} — Campaign Draft",
            preheader_text="",
            from_name_suggestion=ds.brand_name,
        )
    )
    working_blocks = (
        [b.model_copy(deep=True) for b in current_doc.blocks] if current_doc else []
    )
    next_version = (current_doc.version + 1) if current_doc else 1

    thought_chunks: list[str] = []
    ops_applied: list[str] = []
    conflict_notes: list[str] = []
    learned_rules: list[str] = []
    assistant_reply = ""
    email_mutated = False
    parse_errors: list[str] = []
    stream_errors: list[str] = []
    saw_completed = False
    total_usage = TokenUsage(model=active_model)
    last_interaction_id: str | None = None
    parser = IncrementalOpParser()

    async def _run_stream_call(
        prompt_text: str, thinking_level: str, call_model: str
    ) -> AsyncIterator[Any]:
        last_exc: Exception | None = None
        for attempt in range(3):
            yielded_any = False
            try:
                stream = await ai.aio.interactions.create(
                    model=call_model,
                    system_instruction=system_instruction,
                    input=prompt_text,
                    stream=True,
                    generation_config={
                        "temperature": 0.45 if mode == "create" else 0.25,
                        "max_output_tokens": 16384 if mode == "create" else 12288,
                        "thinking_level": thinking_level,
                        "thinking_summaries": "auto",
                    },
                    store=False,
                )
                async for ev in stream:
                    yielded_any = True
                    yield ev
                return
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_exc = exc
                if not yielded_any and attempt < 2:
                    yield {"event_type": "internal.retry", "attempt": attempt + 1, "reason": str(exc)}
                    await asyncio.sleep(1.0 * (attempt + 1))
                else:
                    raise RuntimeError(f"Gemini stream failed after retries: {last_exc}") from exc

    async def _consume_stream(
        prompt_text: str, thinking_level: str, call_model: str
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        nonlocal working_envelope, working_blocks, assistant_reply, email_mutated, total_usage, last_interaction_id, saw_completed

        async for event in _run_stream_call(prompt_text, thinking_level, call_model):
            ev_type = getattr(event, "event_type", None) or (
                event.get("event_type") if isinstance(event, dict) else None
            )

            if ev_type in ("error", "interaction.failed", "interaction.cancelled"):
                err_obj = getattr(event, "error", None) or (
                    event.get("error") if isinstance(event, dict) else None
                )
                err_msg = str(getattr(err_obj, "message", None) or err_obj or f"Stream ended with {ev_type}")
                stream_errors.append(err_msg)
                continue

            if ev_type == "internal.retry":
                yield (
                    "agent.status",
                    {
                        "status": "retrying",
                        "message": f"Transient Gemini error, retrying (attempt {event.get('attempt', 1)})...",
                    },
                )
                continue

            if ev_type == "step.delta":
                delta = getattr(event, "delta", None) or (
                    event.get("delta") if isinstance(event, dict) else None
                )
                d_type = getattr(delta, "type", None) or (
                    delta.get("type") if isinstance(delta, dict) else None
                )

                if d_type == "thought_summary":
                    t_text = _extract_thought_delta_text(delta)
                    if t_text:
                        thought_chunks.append(t_text)
                        yield ("thought.delta", {"text": t_text})

                elif d_type == "text":
                    chunk_text = getattr(delta, "text", "") or (
                        delta.get("text", "") if isinstance(delta, dict) else ""
                    )
                    for sig in parser.feed(chunk_text):
                        if sig.kind == "block_started":
                            yield (
                                "block.started",
                                {
                                    "block_id": sig.block_id,
                                    "block_type": sig.block_type,
                                    "label": sig.label,
                                    "mode": mode,
                                },
                            )
                        elif sig.kind == "block_html_progress":
                            yield (
                                "block.progress",
                                {
                                    "block_id": sig.block_id,
                                    "label": sig.label,
                                    "chars_received": sig.chars_received,
                                },
                            )
                        elif sig.kind == "parse_error":
                            parse_errors.append(sig.error or "Invalid JSON")
                        elif sig.kind == "op_ready" and sig.op is not None:
                            op = sig.op
                            op_name = str(op.get("op", "")).strip()

                            if op_name == "set_envelope":
                                working_envelope = EmailEnvelope(
                                    subject_line=str(op.get("subject_line") or working_envelope.subject_line),
                                    preheader_text=str(op.get("preheader_text") or ""),
                                    from_name_suggestion=str(
                                        op.get("from_name_suggestion") or ds.brand_name
                                    ),
                                    reasoning=str(op.get("reasoning") or ""),
                                    design_rules_applied=[
                                        str(r) for r in (op.get("design_rules_applied") or [])
                                    ],
                                )
                                email_mutated = True
                                ops_applied.append("set_envelope")
                                doc_snapshot = compile_email_document(
                                    working_envelope, working_blocks, ds, version=next_version
                                )
                                yield (
                                    "envelope.updated",
                                    {
                                        "envelope": working_envelope.model_dump(),
                                        "compiled_html": doc_snapshot.compiled_html,
                                    },
                                )

                            elif op_name == "upsert_block":
                                working_blocks, committed_block, action = _apply_upsert_block(
                                    working_blocks, op
                                )
                                email_mutated = True
                                ops_applied.append(f"{action}:{committed_block.block_id}")
                                doc_snapshot = compile_email_document(
                                    working_envelope, working_blocks, ds, version=next_version
                                )
                                yield (
                                    "block.committed",
                                    {
                                        "action": action,
                                        "block": committed_block.model_dump(),
                                        "blocks": [b.model_dump() for b in working_blocks],
                                        "compiled_html": doc_snapshot.compiled_html,
                                        "qa_report": doc_snapshot.qa_report.model_dump(),
                                    },
                                )

                            elif op_name == "remove_block":
                                rem_id = str(op.get("block_id") or "").strip()
                                before = len(working_blocks)
                                working_blocks = [b for b in working_blocks if b.block_id != rem_id]
                                if len(working_blocks) < before:
                                    email_mutated = True
                                    ops_applied.append(f"removed:{rem_id}")
                                    doc_snapshot = compile_email_document(
                                        working_envelope, working_blocks, ds, version=next_version
                                    )
                                    yield (
                                        "block.removed",
                                        {
                                            "block_id": rem_id,
                                            "blocks": [b.model_dump() for b in working_blocks],
                                            "compiled_html": doc_snapshot.compiled_html,
                                            "qa_report": doc_snapshot.qa_report.model_dump(),
                                        },
                                    )

                            elif op_name == "brand_conflict_note":
                                note = str(op.get("note") or "").strip()
                                if note:
                                    conflict_notes.append(note)
                                    yield ("brand.conflict_note", {"note": note})

                            elif op_name == "learn_preference":
                                rule = str(op.get("rule") or "").strip()
                                raw_cat = str(op.get("category") or "copy").strip()
                                cat = raw_cat if raw_cat in {"copy", "visual", "structure", "subject", "cta"} else "copy"
                                if rule:
                                    pref = LearnedPreference(
                                        pref_id=f"pref_{uuid.uuid4().hex[:8]}",
                                        rule=rule,
                                        category=cat,  # type: ignore[arg-type]
                                        learned_from_prompt=user_message[:140],
                                    )
                                    db.add_learned_preference(ds.brand_id, pref)
                                    learned_rules.append(rule)
                                    yield ("preference.learned", {"preference": pref.model_dump()})

                            elif op_name == "assistant_message":
                                msg_text = str(op.get("text") or "").strip()
                                if msg_text:
                                    assistant_reply = msg_text
                                    yield ("assistant.message", {"text": msg_text})

            elif ev_type == "interaction.completed":
                inter = getattr(event, "interaction", None) or (
                    event.get("interaction") if isinstance(event, dict) else None
                )
                if inter is not None:
                    inter_status = getattr(inter, "status", None) or (
                        inter.get("status") if isinstance(inter, dict) else None
                    )
                    if inter_status != "requires_continuation":
                        saw_completed = True
                    if inter_status in ("failed", "cancelled"):
                        stream_errors.append(f"Gemini interaction status: {inter_status}")
                    inter_id = getattr(inter, "id", None) or (
                        inter.get("id") if isinstance(inter, dict) else None
                    )
                    if inter_id:
                        last_interaction_id = str(inter_id)
                    raw_usage = getattr(inter, "usage", None) or (
                        inter.get("usage") if isinstance(inter, dict) else None
                    )
                    total_usage = total_usage.add(usage_from_sdk(raw_usage, call_model))

    used_model = active_model
    try:
        if "flash-lite" in active_model:
            thinking = "high" if mode == "create" else ("low" if merged_targets else "medium")
        else:
            thinking = "low"
        async for sse_pair in _consume_stream(turn_prompt, thinking, active_model):
            yield sse_pair

        needs_escalation = (
            (not saw_completed and not email_mutated)
            or (bool(stream_errors) and not email_mutated)
            or (mode == "create" and not email_mutated)
            or (not email_mutated and not assistant_reply)
        )

        # Cascade escalation: if fast model dropped mid-stream, emitted 0 ops, or malformed JSON, retry/escalate
        if needs_escalation:
            escalation_model = (
                settings.gemini_fallback_model
                if active_model != settings.gemini_fallback_model
                else active_model
            )
            used_model = escalation_model
            reason = (
                "; ".join(stream_errors[:2] or parse_errors[:2])
                or "empty or incomplete primary stream"
            )
            yield (
                "agent.status",
                {
                    "status": "recovering",
                    "message": f"Primary stream incomplete ({reason}). Retrying with {escalation_model}...",
                },
            )
            parser = IncrementalOpParser()
            saw_completed = False
            stream_errors.clear()
            repair_prompt = (
                f"{turn_prompt}\n\n"
                f"IMPORTANT: Respond strictly with valid standalone JSON objects (set_envelope / upsert_block / assistant_message) "
                f"with properly escaped quotes inside html_fragment."
            )
            async for sse_pair in _consume_stream(repair_prompt, "low", escalation_model):
                yield sse_pair

        if not email_mutated and not assistant_reply and (not saw_completed or total_usage.total_tokens == 0 or stream_errors):
            detail = "; ".join(stream_errors[:2]) or "The model returned an empty/interrupted stream (possible Free Tier rate limit)."
            yield ("error", {"message": f"Generation interrupted: {detail} Please retry in a few seconds."})
            return

    except asyncio.CancelledError:
        return
    except Exception as exc:
        yield ("error", {"message": str(exc)})
        return

    final_doc: EmailDocument | None = current_doc
    saved_version: int | None = current_doc.version if current_doc else None

    if email_mutated and working_blocks:
        compiled = compile_email_document(
            working_envelope, working_blocks, ds, version=next_version
        )
        final_doc = db.save_email_version(session_id, compiled)
        saved_version = final_doc.version
    elif email_mutated and not working_blocks and current_doc:
        # Never commit an empty email if all blocks were accidentally dropped
        final_doc = current_doc
        saved_version = current_doc.version

    if last_interaction_id:
        db.update_session_meta(session_id, latest_interaction_id=last_interaction_id)

    if not assistant_reply:
        if email_mutated:
            assistant_reply = (
                f"Updated the email ({len(ops_applied)} operation{'s' if len(ops_applied) != 1 else ''}). "
                "Click any section in the preview to inspect the reasoning."
            )
        else:
            assistant_reply = "No email changes were needed for that message."
        yield ("assistant.message", {"text": assistant_reply})

    latency_ms = int((time.perf_counter() - start_ts) * 1000)
    trace = TurnTrace(
        mode=mode,
        model=used_model,
        thought_summary="".join(thought_chunks).strip(),
        ops_applied=ops_applied,
        brand_conflict_notes=conflict_notes,
        learned_preferences=learned_rules,
        latency_ms=latency_ms,
        usage=total_usage,
    )

    assistant_msg = db.add_message(
        session_id,
        "assistant",
        assistant_reply,
        email_version=saved_version,
        trace=trace,
    )

    yield (
        "turn.completed",
        {
            "message": assistant_msg.model_dump(),
            "document": final_doc.model_dump() if final_doc else None,
            "versions": db.list_email_versions(session_id),
            "trace": trace.model_dump(),
        },
    )
