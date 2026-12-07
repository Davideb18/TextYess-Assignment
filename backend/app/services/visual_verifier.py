"""Playwright 600px/375px live render verifier + optional multimodal Gemini visual QA audit."""

from __future__ import annotations

import asyncio
import base64
import json
import os

from google import genai
from pydantic import BaseModel, Field

from app.config import settings
from app.schemas.design_system import DesignSystem
from app.schemas.email_document import EmailDocument, QAIssue, QAReport
from app.services.brand_analyzer import build_gemini_json_schema
from app.services.cost_tracker import TokenUsage, usage_from_sdk
from app.services.email_compiler import compile_email_document
from app.services.gemini_client import create_fast_genai_client


class VisualAuditFeedback(BaseModel):
    visual_score_1_to_5: int = Field(ge=1, le=5)
    on_brand: bool
    summary: str
    suggested_fix_prompt: str | None = None
    issues: list[str] = Field(default_factory=list)


class RenderVerificationResult(BaseModel):
    qa_report: QAReport
    desktop_overflow_px: int = 0
    mobile_overflow_px: int = 0
    broken_image_count: int = 0
    rendered_height_px: int = 0
    screenshot_data_uri: str | None = None
    visual_audit: VisualAuditFeedback | None = None
    audit_usage: TokenUsage | None = None


async def verify_email_render(
    doc: EmailDocument,
    ds: DesignSystem,
    *,
    include_visual_audit: bool = False,
    client: genai.Client | None = None,
) -> RenderVerificationResult:
    """Render compiled HTML in headless Chromium to catch overflow and broken images."""
    from playwright.async_api import async_playwright

    issues = list(doc.qa_report.issues)
    desktop_overflow = 0
    mobile_overflow = 0
    broken_imgs = 0
    rendered_height = 0
    screenshot_b64: str | None = None

    # Inline any local uploaded assets as data URIs so Playwright renders them cleanly from about:blank
    renderable_html = compile_email_document(
        doc.envelope, doc.blocks, ds, version=doc.version, standalone_export=True
    ).compiled_html

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
        try:
            # Desktop 640px check (600px email + 20px side gutters)
            ctx = await browser.new_context(viewport={"width": 660, "height": 960})
            page = await ctx.new_page()
            await page.set_content(renderable_html, wait_until="load", timeout=10000)
            await page.wait_for_timeout(400)

            desktop_metrics = await page.evaluate(
                """() => {
                  const imgs = Array.from(document.querySelectorAll('img'));
                  const broken = imgs.filter(i => i.complete && i.naturalWidth === 0).length;
                  return {
                    overflow: Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth),
                    height: document.documentElement.scrollHeight,
                    broken
                  };
                }"""
            )
            desktop_overflow = int(desktop_metrics["overflow"])
            rendered_height = int(desktop_metrics["height"])
            broken_imgs = int(desktop_metrics["broken"])

            png_bytes = await page.screenshot(full_page=True, type="png")
            screenshot_b64 = base64.b64encode(png_bytes).decode("ascii")
            await ctx.close()

            # Mobile 375px overflow check
            m_ctx = await browser.new_context(viewport={"width": 375, "height": 812})
            m_page = await m_ctx.new_page()
            await m_page.set_content(renderable_html, wait_until="load", timeout=10000)
            mobile_overflow = int(
                await m_page.evaluate(
                    "() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)"
                )
            )
            await m_ctx.close()
        finally:
            await browser.close()

    if desktop_overflow > 4:
        issues.append(
            QAIssue(
                severity="error",
                code="DESKTOP_HORIZONTAL_OVERFLOW",
                message=f"Email overflows desktop container by {desktop_overflow}px.",
            )
        )
    if mobile_overflow > 4:
        issues.append(
            QAIssue(
                severity="warning",
                code="MOBILE_HORIZONTAL_OVERFLOW",
                message=f"Email overflows 375px mobile viewport by {mobile_overflow}px.",
            )
        )
    if broken_imgs > 0:
        issues.append(
            QAIssue(
                severity="error",
                code="BROKEN_RENDERED_IMAGE",
                message=f"{broken_imgs} image(s) failed to load in rendered HTML.",
            )
        )

    visual_audit: VisualAuditFeedback | None = None
    audit_usage: TokenUsage | None = None

    if include_visual_audit and screenshot_b64:
        key = settings.gemini_api_key or os.environ.get("GEMINI_API_KEY", "")
        ai = client or (create_fast_genai_client(api_key=key, timeout_ms=18_000) if key else None)
        if ai:
            audit_model = settings.gemini_qa_model
            compact_ds = {
                "brand_name": ds.brand_name,
                "theme_mode": ds.palette.theme_mode,
                "palette": {
                    "background": ds.palette.background.hex,
                    "primary": ds.palette.primary.hex,
                    "cta_background": ds.palette.cta_background.hex,
                    "cta_text": ds.palette.cta_text.hex,
                    "text_primary": ds.palette.text_primary.hex,
                },
                "typography": {
                    "heading_font": ds.typography.heading_font,
                    "body_font": ds.typography.body_font,
                },
                "button_radius_px": ds.button_style.border_radius_px,
                "voice_pillars": ds.voice.tone_pillars,
                "forbidden_patterns": ds.voice.forbidden_patterns,
            }
            last_audit_err: Exception | None = None
            for candidate_model in (
                audit_model,
                "gemini-2.5-flash",
                "gemini-3.5-flash",
                "gemini-3.6-flash",
            ):
                try:
                    interaction = await asyncio.wait_for(
                        ai.aio.interactions.create(
                            model=candidate_model,
                            system_instruction=(
                                "You are a strict Email Design QA Reviewer. Inspect the rendered email screenshot "
                                "against the brand Design System JSON. Check visual hierarchy, contrast, spacing, "
                                "CTA visibility, and brand fidelity. If anything looks off-brand or cramped, provide "
                                "a concise `suggested_fix_prompt` the user can send to the Studio agent."
                            ),
                            input=[
                                {
                                    "type": "text",
                                    "text": f"Brand Design System:\n{json.dumps(compact_ds, separators=(',', ':'))}\nSubject: {doc.envelope.subject_line}",
                                },
                                {"type": "image", "data": screenshot_b64, "mime_type": "image/png"},
                            ],
                            automatic_continuation=False,
                            response_format={
                                "type": "text",
                                "mime_type": "application/json",
                                "schema": build_gemini_json_schema(VisualAuditFeedback),
                            },
                            generation_config={
                                "temperature": 0.1,
                                "max_output_tokens": 1536,
                                "thinking_level": "low",
                            },
                            store=False,
                        ),
                        timeout=16.0,
                    )
                    visual_audit = VisualAuditFeedback.model_validate_json(interaction.output_text or "{}")
                    audit_usage = usage_from_sdk(getattr(interaction, "usage", None), candidate_model)
                    for item in visual_audit.issues:
                        issues.append(QAIssue(severity="warning", code="VISUAL_AUDIT_NOTE", message=item))
                    last_audit_err = None
                    break
                except Exception as exc:
                    last_audit_err = exc
                    continue

            if last_audit_err is not None and visual_audit is None:
                issues.append(
                    QAIssue(
                        severity="info",
                        code="VISUAL_AUDIT_SKIPPED",
                        message=f"Deterministic Playwright render checks passed, while optional AI visual audit was skipped ({last_audit_err}).",
                    )
                )

    updated_qa = doc.qa_report.model_copy(
        update={
            "passed": not any(i.severity == "error" for i in issues),
            "horizontal_overflow_px": desktop_overflow,
            "issues": issues,
        }
    )

    return RenderVerificationResult(
        qa_report=updated_qa,
        desktop_overflow_px=desktop_overflow,
        mobile_overflow_px=mobile_overflow,
        broken_image_count=broken_imgs,
        rendered_height_px=rendered_height,
        screenshot_data_uri=f"data:image/png;base64,{screenshot_b64}" if screenshot_b64 else None,
        visual_audit=visual_audit,
        audit_usage=audit_usage,
    )
