"""Streaming Studio Agent harness: task-routed OpenRouter creation, surgical edits, reasoning, and learning loop."""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Literal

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
from app.services.cost_tracker import TokenUsage, usage_from_openrouter
from app.services.email_compiler import compile_email_document
from app.services.openrouter_client import (
    OpenRouterClient,
    build_task_cascade,
    is_transient_demand_error,
)
from app.services.stream_protocol import IncrementalOpParser


def build_brand_system_instruction(ds: DesignSystem) -> str:
    """Build compact, prompt-cache-friendly system instruction for a brand."""
    compact_brand = {
        "brand_name": ds.brand_name,
        "website_url": ds.website_url,
        "tagline": ds.tagline[:140],
        "brand_summary": ds.brand_summary[:260],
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
            "heading_stack": ds.typography.email_safe_heading_stack,
            "body_stack": ds.typography.email_safe_body_stack,
            "heading_weight": ds.typography.heading_weight,
            "heading_case": ds.typography.heading_case,
            "base_size_px": ds.typography.base_size_px,
            "line_height": ds.typography.line_height,
        },
        "button": {
            "radius_px": ds.button_style.border_radius_px,
            "pad": f"{ds.button_style.padding_v_px}px {ds.button_style.padding_h_px}px",
            "case": ds.button_style.text_transform,
            "weight": ds.button_style.font_weight,
        },
        "layout": {
            "width_px": ds.layout.email_width_px,
            "density": ds.layout.density,
            "card_radius_px": ds.layout.card_radius_px,
            "header_style": ds.layout.header_style,
        },
        "voice": {
            "lang": ds.voice.primary_language,
            "formality": ds.voice.formality,
            "persona": ds.voice.persona_summary[:220],
            "pillars": ds.voice.tone_pillars[:5],
            "forbidden": ds.voice.forbidden_patterns[:6],
            "samples": [s[:140] for s in ds.voice.real_copy_examples[:2]],
            "ctas": ds.voice.cta_style_examples[:3],
            "emoji": ds.voice.emoji_policy,
            "exclamation": ds.voice.exclamation_policy,
        },
        "verified_assets": [
            {
                "role": a.role,
                "url": a.url,
                "alt": a.alt_text[:90],
                **({"tone": a.visual_tone} if a.visual_tone else {}),
            }
            for a in ds.assets[:16]
        ],
        "verified_links": ds.navigation_links[:24],
        "learned_preferences": [
            {"cat": p.category, "rule": p.rule} for p in ds.learned_preferences
        ],
    }

    return f"""You are an e-commerce Email Designer & Copywriter Agent strictly obeying the Brand Design System below.

BRAND_DS={json.dumps(compact_brand, ensure_ascii=False, separators=(",", ":"))}

OUTPUT PROTOCOL (STRICT NDJSON — one standalone JSON object per op, NO markdown fences, NO wrapper array, NO prose outside JSON):
1. `set_envelope` (emit FIRST on new emails or when subject/preheader changes):
{{"op":"set_envelope","subject_line":"...","preheader_text":"...","from_name_suggestion":"{ds.brand_name}","reasoning":"Why this subject/preheader fits brand voice & goal.","design_rules_applied":["voice.lang",...]}}
2. `upsert_block` (create or surgically replace one section; ALWAYS put block_id, block_type, label BEFORE html_fragment):
{{"op":"upsert_block","block_id":"header-brand","block_type":"header|hero|body_copy|offer_banner|product_grid|feature_list|testimonial|cta_band|divider|footer","label":"Section Label","insert_after":null,"html_fragment":"<table role=\\"presentation\\" width=\\"100%\\" cellpadding=\\"0\\" cellspacing=\\"0\\" border=\\"0\\">...</table>","reasoning":{{"why_visual":"...","why_copy":"...","tokens_used":["palette.primary (#...)"],"brand_citations":["..."]}}}}
3. `remove_block`: {{"op":"remove_block","block_id":"..."}}
4. `brand_conflict_note` (ONLY when user prompt conflicts with brand rules): {{"op":"brand_conflict_note","note":"..."}}
5. `learn_preference` (ONLY for reusable style rules for future emails, NEVER one-off campaign facts): {{"op":"learn_preference","category":"copy|visual|structure|subject|cta","rule":"..."}}
6. `assistant_message` (ALWAYS emit LAST, in the user's message language): {{"op":"assistant_message","text":"Concise summary of what was built or updated."}}

ENGINEERING & DESIGN RULES:
- Email-client-safe HTML: nested `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">`, `<tr>`, `<td>`, 100% inline `style="..."` CSS. Use `<td class="stack-col" width="50%" valign="top">` for 2-column rows. Never use CSS Grid, Flexbox columns, or `<script>`.
- Keep every `html_fragment` clean and concise (~500–1,400 chars per block, no HTML comments, no redundant nested wrappers) so streaming stays fast and total HTML stays compact.
- Obey `palette.theme_mode` (especially dark themes!) and ensure >=4.5:1 WCAG text contrast.
- Bulletproof CTAs: padded `<a>` inside a colored `<td>` matching `palette.cta_background`, `palette.cta_text`, and `button.radius_px` / `button.case`. If `palette.cta_background` has low contrast against `palette.background` (e.g. white button on light canvas), add an explicit `border:1.5px solid <cta_text>` so the button boundary remains crisp.
- ASSETS & IMAGES (DYNAMIC AI SELECTION): You are given the brand's real `verified_assets` catalog. Dynamically choose ONLY images whose `alt`/URL genuinely fits the user's campaign and the exact block copy next to it (copy each chosen `verified_assets[].url` verbatim including its full query string; never pair an image labeled for one product/company with a different story, and never invent image URLs). When the user targets or shifts to a specific audience, gender, or category (e.g. menswear, womenswear, home, audio), immediately swap the hero/feature imagery to a matching verified asset—any verified `hero`, `product`, or `lifestyle` asset whose `alt`/URL matches the request may be used in a hero block (do NOT skip a clearly matching `product`/`lifestyle` asset just because `role="hero"` entries have blank `alt` text). If no verified image fits a block, design a clean typographic card instead of forcing an unrelated photo.
- LOGOS & HEADER CONTRAST: Inspect `tone` on `role="logo"` entries in `verified_assets`. NEVER place a `"dark_on_transparent"` logo directly on a dark cell or a `"light_on_transparent"` logo directly on a light cell; instead either render a crisp typographic brand wordmark in `palette.text_primary` or place the logo inside a subtle contrasting pill/bar (`#F8FAFC` for dark-ink logos, `#141414` for light-ink logos).
- LINKS (DYNAMIC AI SELECTION): You are given the brand's real `verified_links` catalog (spanning nav, content, products, and footer). Dynamically pick ONLY links whose real destination matches the CTA or card label, and apply user-supplied `https://...` URLs verbatim. NEVER point multiple distinct items/stories to the same generic page (e.g. `/about`); if specific item URLs are absent from `verified_links`, omit fake per-item "Read more" links and rely on honest CTAs pointing to matching verified links or `website_url`. Include a clean unsubscribe `footer` in the brand's language using `#unsubscribe`.
- Default copy language matches `voice.lang` and `voice.formality` unless the user asks for another language. Always obey `learned_preferences`.
- GRADIENTS & VISUAL EFFECTS: put `background-color` fallback BEFORE `background-image: linear-gradient(...)` directly on the target `<td>` using clearly visible color stops (incorporating `palette.primary`, `palette.accent`, or distinct contrast—never near-identical dark shades).
- CONFLICTS: honor factual campaign details (discount %, dates) while protecting brand palette and `voice.forbidden`, emitting `brand_conflict_note` when balancing tension."""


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


def _build_fallback_footer_block(ds: DesignSystem) -> EmailBlock:
    """Deterministic on-brand footer appended only if a mid-stream drop ended before footer arrived."""
    lang = (ds.voice.primary_language or "en").lower()
    unsub_label = (
        "Disiscriviti"
        if lang == "it"
        else "Se désinscrire"
        if lang == "fr"
        else "Abmelden"
        if lang == "de"
        else "Darse de baja"
        if lang == "es"
        else "Unsubscribe"
    )
    visit_label = (
        "Visita il sito"
        if lang == "it"
        else "Visiter le site"
        if lang == "fr"
        else "Website besuchen"
        if lang == "de"
        else "Visitar el sitio"
        if lang == "es"
        else "Visit website"
    )
    return EmailBlock(
        block_id="footer-brand",
        block_type="footer",
        label="Footer",
        html_fragment=(
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            f'style="background-color:{ds.palette.surface.hex};border-top:1px solid {ds.palette.border.hex};">'
            f'<tr><td align="center" style="padding:24px 20px;font-family:{ds.typography.email_safe_body_stack};'
            f'font-size:12px;line-height:1.6;color:{ds.palette.text_muted.hex};">'
            f'<strong style="color:{ds.palette.text_primary.hex};">{ds.brand_name}</strong><br/>'
            f'<a href="{ds.website_url}" style="color:{ds.palette.text_muted.hex};text-decoration:underline;">{visit_label}</a>'
            f' &nbsp;&middot;&nbsp; '
            f'<a href="#unsubscribe" style="color:{ds.palette.text_muted.hex};text-decoration:underline;">{unsub_label}</a>'
            f"</td></tr></table>"
        ),
        reasoning=BlockReasoning(
            why_visual=f"Applied {ds.palette.surface.hex} surface and {ds.palette.border.hex} divider for clean footer separation.",
            why_copy=f"Deterministic compliance footer in '{lang}' appended after a mid-stream drop so the email remains send-ready.",
            tokens_used=[f"palette.surface ({ds.palette.surface.hex})", f"palette.text_muted ({ds.palette.text_muted.hex})"],
            brand_citations=["email_deliverability.unsubscribe_footer"],
        ),
    )


async def stream_studio_turn(
    *,
    db: Database,
    session_id: str,
    user_message: str,
    model_override: str | None = None,
    target_block_id: str | None = None,
    target_block_ids: list[str] | None = None,
    base_version: int | None = None,
    client: OpenRouterClient | None = None,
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
    current_doc = (
        db.get_email_version(session_id, version=base_version)
        if base_version is not None
        else None
    ) or db.get_email_version(session_id)
    existing_versions = db.list_email_versions(session_id)
    mode: Literal["create", "patch"] = "create" if current_doc is None else "patch"
    is_auto = not model_override or model_override == "auto"

    # Task-specialized default model routing:
    # - `create`: Claude Sonnet 5.5 (editorial craft + clean email-safe HTML structure)
    # - `patch`:  Claude Haiku 5.5 (2-4s surgical diffs, 20x cheaper)
    default_model = (
        settings.openrouter_create_model if mode == "create" else settings.openrouter_patch_model
    )
    active_model = default_model if is_auto else str(model_override)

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

    key = settings.openrouter_api_key or os.environ.get("OPENROUTER_API_KEY", "")
    if client is None and not key:
        yield (
            "error",
            {"message": "OPENROUTER_API_KEY is not configured. Set it in .env and restart."},
        )
        return
    ai = client or OpenRouterClient(api_key=key)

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
    next_version = (max(existing_versions) + 1) if existing_versions else 1

    thought_chunks: list[str] = []
    ops_applied: list[str] = []
    mutated_block_ids_this_turn: list[str] = []
    conflict_notes: list[str] = []
    learned_rules: list[str] = []
    assistant_reply = ""
    email_mutated = False
    parse_errors: list[str] = []
    stream_errors: list[str] = []
    saw_completed = False
    total_usage = TokenUsage(model=active_model)
    last_response_id: str | None = None
    parser = IncrementalOpParser()

    async def _consume_stream(
        prompt_text: str, reasoning_effort: str, call_model: str
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        nonlocal working_envelope, working_blocks, assistant_reply, email_mutated, total_usage, last_response_id, saw_completed

        first_event_timeout = (
            18.0 if ("haiku" in call_model or "flash-lite" in call_model or "luna" in call_model) else 26.0
        )
        messages = [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": prompt_text},
        ]

        async for event in ai.stream_chat_completion(
            model=call_model,
            messages=messages,
            temperature=0.4 if mode == "create" else 0.25,
            max_tokens=12288 if mode == "create" else 8192,
            reasoning_effort=reasoning_effort,
            first_event_timeout=first_event_timeout,
            idle_chunk_timeout=22.0,
        ):
            if event.kind == "error":
                stream_errors.append(event.error or "OpenRouter stream error")
                continue

            if event.kind == "reasoning":
                if event.text:
                    thought_chunks.append(event.text)
                    yield ("thought.delta", {"text": event.text})
                continue

            if event.kind == "text":
                for sig in parser.feed(event.text):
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
                            if committed_block.block_id not in mutated_block_ids_this_turn:
                                mutated_block_ids_this_turn.append(committed_block.block_id)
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

            elif event.kind == "usage" and event.usage:
                resolved_model = event.model or call_model
                if event.response_id:
                    last_response_id = event.response_id
                total_usage = total_usage.add(usage_from_openrouter(event.usage, resolved_model))

            elif event.kind == "done":
                if event.response_id:
                    last_response_id = event.response_id
                saw_completed = True

    used_model = active_model
    last_productive_model: str | None = None
    cascade_attempts = build_task_cascade(mode, active_model, is_auto=is_auto)
    last_failure_reason = ""

    try:
        for idx, (attempt_model, attempt_label) in enumerate(cascade_attempts):
            used_model = attempt_model
            effort = "low"
            ops_before_attempt = len(ops_applied)

            if idx == 0:
                yield (
                    "agent.status",
                    {
                        "status": "connecting",
                        "message": f"Streaming via {attempt_model} ({mode} · {effort} reasoning)...",
                    },
                )
            else:
                yield (
                    "agent.status",
                    {
                        "status": "recovering",
                        "message": (
                            f"Switching to {attempt_label} ({idx + 1}/{len(cascade_attempts)}) "
                            f"after: {last_failure_reason[:90]}"
                        ),
                    },
                )

            parser = IncrementalOpParser()
            saw_completed = False
            stream_errors.clear()
            parse_errors.clear()

            if idx == 0:
                prompt_for_attempt = turn_prompt
            elif mode == "create" and working_blocks:
                already_ids = [b.block_id for b in working_blocks]
                prompt_for_attempt = (
                    f"{turn_prompt}\n\n"
                    f"MID-STREAM RESUME: The previous stream already committed the envelope and these blocks: {already_ids}. "
                    f"Do NOT repeat those blocks. Emit ONLY the remaining blocks needed to finish the email plus final `assistant_message` "
                    f"as valid standalone NDJSON objects."
                )
            elif mode == "patch" and mutated_block_ids_this_turn:
                prompt_for_attempt = (
                    f"{turn_prompt}\n\n"
                    f"MID-STREAM RESUME: The previous stream already updated these blocks: {mutated_block_ids_this_turn}. "
                    f"Do NOT repeat those already-updated blocks. Emit ONLY any remaining requested edits plus final `assistant_message` "
                    f"as valid standalone NDJSON objects."
                )
            else:
                prompt_for_attempt = (
                    f"{turn_prompt}\n\n"
                    "IMPORTANT: Emit valid standalone NDJSON objects (set_envelope / upsert_block / assistant_message) "
                    "with properly escaped double quotes inside html_fragment."
                )

            try:
                async for sse_pair in _consume_stream(prompt_for_attempt, effort, attempt_model):
                    yield sse_pair
            except asyncio.CancelledError:
                return
            except Exception as exc:
                stream_errors.append(str(exc))

            if len(ops_applied) > ops_before_attempt:
                last_productive_model = attempt_model

            create_complete = mode == "create" and len(working_blocks) >= 2 and saw_completed
            patch_complete = mode == "patch" and (email_mutated or bool(assistant_reply)) and saw_completed
            partial_ok = mode == "create" and len(working_blocks) >= 3 and not stream_errors
            if create_complete or patch_complete or partial_ok:
                break

            last_failure_reason = (
                "; ".join(stream_errors[:2] or parse_errors[:2])
                or (
                    "stream ended before creating email blocks"
                    if mode == "create" and len(working_blocks) == 0
                    else "stream ended incomplete"
                )
            )

            if idx < len(cascade_attempts) - 1:
                next_model = cascade_attempts[idx + 1][0]
                if next_model != attempt_model:
                    delay = 0.3
                else:
                    delay = 1.2 if is_transient_demand_error(last_failure_reason) else 0.4
                await asyncio.sleep(delay)

        create_empty_failure = mode == "create" and len(working_blocks) == 0
        patch_empty_failure = mode == "patch" and not email_mutated and not assistant_reply
        if create_empty_failure or patch_empty_failure:
            detail = (
                last_failure_reason
                or "All candidate OpenRouter providers failed on this turn."
            )
            yield (
                "error",
                {
                    "message": (
                        f"Generation interrupted across {len(cascade_attempts)} attempts: {detail} "
                        "Click Retry in a few seconds."
                    )
                },
            )
            return

    except asyncio.CancelledError:
        return
    except Exception as exc:
        yield ("error", {"message": str(exc)})
        return

    final_doc: EmailDocument | None = current_doc
    saved_version: int | None = current_doc.version if current_doc else None

    if email_mutated and working_blocks:
        if mode == "create" and not any(b.block_type == "footer" for b in working_blocks):
            working_blocks.append(_build_fallback_footer_block(ds))
            ops_applied.append("inserted:footer-brand")
        compiled = compile_email_document(
            working_envelope, working_blocks, ds, version=next_version
        )
        final_doc = db.save_email_version(session_id, compiled)
        saved_version = final_doc.version
    elif email_mutated and not working_blocks and current_doc:
        final_doc = current_doc
        saved_version = current_doc.version

    if last_response_id:
        db.update_session_meta(session_id, latest_interaction_id=last_response_id)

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
        model=last_productive_model or used_model,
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
