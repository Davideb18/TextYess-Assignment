"""Playwright 600px/375px live render verifier + optional multimodal OpenRouter visual QA audit."""

from __future__ import annotations

import base64
import io
import json
import os

from PIL import Image
from pydantic import BaseModel, Field

from app.config import settings
from app.schemas.design_system import DesignSystem
from app.schemas.email_document import EmailDocument, QAIssue, QAReport
from app.services.brand_analyzer import build_compact_json_schema, extract_json_object
from app.services.cost_tracker import TokenUsage, usage_from_openrouter
from app.services.email_compiler import compile_email_document
from app.services.openrouter_client import OpenRouterClient, build_task_cascade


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


def _compress_email_capture(png_bytes: bytes) -> str:
    """Downscale tall full-page PNGs into compact JPEGs (~60KB) for fast vision QA & UI preview."""
    with Image.open(io.BytesIO(png_bytes)) as opened:
        rgb = opened.convert("RGB")
        if rgb.width > 660 or rgb.height > 1800:
            rgb.thumbnail((660, 1800), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=76, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


WAIT_FOR_IMAGES_JS = """() => Promise.race([
  Promise.all(
    Array.from(document.images)
      .filter(img => !img.complete)
      .map(img => new Promise(res => { img.onload = img.onerror = res; }))
  ),
  new Promise(res => setTimeout(res, 3500))
])"""


async def verify_email_render(
    doc: EmailDocument,
    ds: DesignSystem,
    *,
    include_visual_audit: bool = False,
    client: OpenRouterClient | None = None,
) -> RenderVerificationResult:
    """Render compiled HTML in headless Chromium to catch overflow and broken images."""
    from playwright.async_api import async_playwright

    issues = list(doc.qa_report.issues)
    desktop_overflow = 0
    mobile_overflow = 0
    broken_imgs = 0
    rendered_height = 0
    screenshot_jpeg_b64: str | None = None

    renderable_html = compile_email_document(
        doc.envelope, doc.blocks, ds, version=doc.version, standalone_export=True
    ).compiled_html

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
        try:
            ctx = await browser.new_context(viewport={"width": 660, "height": 960})
            page = await ctx.new_page()
            await page.set_content(renderable_html, wait_until="domcontentloaded", timeout=8000)
            await page.evaluate(WAIT_FOR_IMAGES_JS)
            await page.wait_for_timeout(200)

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
            screenshot_jpeg_b64 = _compress_email_capture(png_bytes)
            await ctx.close()

            m_ctx = await browser.new_context(viewport={"width": 375, "height": 812})
            m_page = await m_ctx.new_page()
            await m_page.set_content(renderable_html, wait_until="domcontentloaded", timeout=8000)
            await m_page.evaluate(WAIT_FOR_IMAGES_JS)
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

    if include_visual_audit and screenshot_jpeg_b64:
        key = settings.openrouter_api_key or os.environ.get("OPENROUTER_API_KEY", "")
        ai = client or (OpenRouterClient(api_key=key) if key else None)
        if ai:
            audit_schema = json.dumps(build_compact_json_schema(VisualAuditFeedback), separators=(",", ":"))
            compact_ds = {
                "brand_name": ds.brand_name,
                "theme_mode": ds.palette.theme_mode,
                "palette": {
                    "background": ds.palette.background.hex,
                    "surface": ds.palette.surface.hex,
                    "primary": ds.palette.primary.hex,
                    "accent": ds.palette.accent.hex,
                    "cta_background": ds.palette.cta_background.hex,
                    "cta_text": ds.palette.cta_text.hex,
                    "text_primary": ds.palette.text_primary.hex,
                },
                "typography": {
                    "heading_font": ds.typography.heading_font,
                    "body_font": ds.typography.body_font,
                },
                "button_radius_px": ds.button_style.border_radius_px,
            }
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are an Email Visual & Layout QA Reviewer. Inspect the rendered email screenshot "
                        "against the brand visual Design System JSON. Evaluate visual hierarchy, palette adherence, "
                        "text/CTA contrast legibility, spacing, image fit, and whether the Subject matches the "
                        "visible hero offer. Do NOT penalize user-requested promotional discounts or time windows. "
                        "Output ONLY valid JSON matching the schema."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                f"SCHEMA={audit_schema}\n"
                                f"Brand Design System:\n{json.dumps(compact_ds, separators=(',', ':'))}\n"
                                f"Subject: {doc.envelope.subject_line}"
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{screenshot_jpeg_b64}"},
                        },
                    ],
                },
            ]

            last_audit_err: Exception | None = None
            qa_cascade = build_task_cascade("qa", settings.openrouter_qa_model, is_auto=True)
            for candidate_model, _ in qa_cascade:
                resp_fmt = None if candidate_model.startswith("anthropic/") else {"type": "json_object"}
                try:
                    resp = await ai.chat_completion(
                        model=candidate_model,
                        messages=messages,
                        temperature=0.1,
                        max_tokens=1024,
                        response_format=resp_fmt,
                        reasoning_effort="low",
                        timeout=14.0,
                    )
                    visual_audit = VisualAuditFeedback.model_validate_json(
                        extract_json_object(resp.content)
                    )
                    audit_usage = usage_from_openrouter(resp.usage, resp.model or candidate_model)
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
                        message=(
                            "Deterministic Playwright render checks passed, while optional AI visual audit "
                            f"was skipped ({last_audit_err})."
                        ),
                    )
                )

    updated_qa = doc.qa_report.model_copy(
        update={
            "passed": not any(i.severity == "error" for i in issues),
            "issues": issues,
        }
    )

    return RenderVerificationResult(
        qa_report=updated_qa,
        desktop_overflow_px=desktop_overflow,
        mobile_overflow_px=mobile_overflow,
        broken_image_count=broken_imgs,
        rendered_height_px=rendered_height,
        screenshot_data_uri=f"data:image/jpeg;base64,{screenshot_jpeg_b64}" if screenshot_jpeg_b64 else None,
        visual_audit=visual_audit,
        audit_usage=audit_usage,
    )
