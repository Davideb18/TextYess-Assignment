import pytest

from app.schemas.design_system import (
    ButtonStyleSpec,
    ColorToken,
    DesignSystem,
    LayoutStyleSpec,
    PaletteSpec,
    TypographySpec,
    VoiceProfile,
)
from app.schemas.email_document import EmailBlock, EmailEnvelope
from app.services.email_compiler import compile_email_document
from app.services.visual_verifier import verify_email_render


@pytest.mark.asyncio
async def test_playwright_render_verifier_detects_clean_and_overflow_emails() -> None:
    ds = DesignSystem(
        brand_id="brand_qa_test",
        website_url="https://example.com",
        brand_name="QA Brand",
        brand_summary="Test brand for render verification.",
        palette=PaletteSpec(
            theme_mode="light",
            background=ColorToken(hex="#FFFFFF"),
            surface=ColorToken(hex="#F5F5F5"),
            primary=ColorToken(hex="#111111"),
            secondary=ColorToken(hex="#555555"),
            accent=ColorToken(hex="#2563EB"),
            text_primary=ColorToken(hex="#111111"),
            text_muted=ColorToken(hex="#555555"),
            cta_background=ColorToken(hex="#111111"),
            cta_text=ColorToken(hex="#FFFFFF"),
            border=ColorToken(hex="#E5E5E5"),
        ),
        typography=TypographySpec(heading_font="Georgia", body_font="Arial"),
        button_style=ButtonStyleSpec(border_radius_px=4),
        layout=LayoutStyleSpec(email_width_px=600),
        voice=VoiceProfile(primary_language="en", persona_summary="Clear and crisp."),
    )

    clean_doc = compile_email_document(
        EmailEnvelope(subject_line="Clean Layout"),
        [
            EmailBlock(
                block_id="hero",
                block_type="hero",
                label="Hero",
                html_fragment='<table role="presentation" width="100%"><tr><td style="padding:24px;color:#111111;background-color:#FFFFFF;"><h1>Hello World</h1></td></tr></table>',
            )
        ],
        ds,
    )
    clean_res = await verify_email_render(clean_doc, ds, include_visual_audit=False)
    assert clean_res.desktop_overflow_px == 0
    assert clean_res.mobile_overflow_px == 0
    assert clean_res.broken_image_count == 0
    assert clean_res.qa_report.passed is True
    assert clean_res.screenshot_data_uri is not None

    overflow_doc = compile_email_document(
        EmailEnvelope(subject_line="Wide Overflow"),
        [
            EmailBlock(
                block_id="wide",
                block_type="body_copy",
                label="Wide",
                html_fragment='<table role="presentation" width="950"><tr><td style="width:950px;min-width:950px;">Wide block</td></tr></table>',
            )
        ],
        ds,
    )
    overflow_res = await verify_email_render(overflow_doc, ds, include_visual_audit=False)
    assert overflow_res.desktop_overflow_px > 4
    assert overflow_res.qa_report.passed is False
    assert any(i.code == "DESKTOP_HORIZONTAL_OVERFLOW" for i in overflow_res.qa_report.issues)
