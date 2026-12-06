from app.schemas.design_system import (
    BrandAsset,
    ButtonStyleSpec,
    ColorToken,
    DesignSystem,
    LayoutStyleSpec,
    PaletteSpec,
    TypographySpec,
    VoiceProfile,
)
from app.schemas.email_document import BlockReasoning, EmailBlock, EmailEnvelope
from app.services.email_compiler import compile_email_document


def _sample_design_system(*, dark: bool = False) -> DesignSystem:
    return DesignSystem(
        brand_id="brand_test1",
        website_url="https://brand.example.com",
        brand_name="Atelier Test",
        brand_summary="Minimalist leather goods.",
        palette=PaletteSpec(
            theme_mode="dark" if dark else "light",
            background=ColorToken(hex="#0B0B0B" if dark else "#FAF8F5"),
            surface=ColorToken(hex="#161616" if dark else "#F0ECE4"),
            primary=ColorToken(hex="#FFFFFF" if dark else "#1B2A4A"),
            secondary=ColorToken(hex="#9A9A9A" if dark else "#6B5E4C"),
            accent=ColorToken(hex="#D71921"),
            text_primary=ColorToken(hex="#F5F5F5" if dark else "#1C1C1C"),
            text_muted=ColorToken(hex="#A0A0A0" if dark else "#5C5C5C"),
            cta_background=ColorToken(hex="#FFFFFF" if dark else "#1B2A4A"),
            cta_text=ColorToken(hex="#0B0B0B" if dark else "#FFFFFF"),
            border=ColorToken(hex="#2A2A2A" if dark else "#E2DDD4"),
        ),
        typography=TypographySpec(heading_font="Georgia", body_font="Helvetica Neue"),
        button_style=ButtonStyleSpec(border_radius_px=2),
        layout=LayoutStyleSpec(email_width_px=600),
        voice=VoiceProfile(
            primary_language="en",
            persona_summary="Understated and refined.",
            exclamation_policy="never",
        ),
        assets=[
            BrandAsset(
                asset_id="logo_1",
                role="logo",
                url="https://brand.example.com/logo.png",
                alt_text="Atelier Test Logo",
            )
        ],
    )


def test_compiler_sanitizes_scripts_replaces_hallucinated_images_and_inlines_css() -> None:
    ds = _sample_design_system(dark=False)
    envelope = EmailEnvelope(
        subject_line="Autumn Collection!",
        preheader_text="Handcrafted silhouettes.",
    )
    blocks = [
        EmailBlock(
            block_id="header",
            block_type="header",
            label="Header",
            html_fragment=(
                '<table role="presentation" width="100%"><tr><td>'
                '<img src="https://brand.example.com/logo.png" alt="Logo" />'
                '<script>alert("xss")</script>'
                '<a href="javascript:alert(1)" onclick="evil()">Shop</a>'
                "</td></tr></table>"
            ),
            reasoning=BlockReasoning(why_visual="Brand header"),
        ),
        EmailBlock(
            block_id="hero",
            block_type="hero",
            label="Hero",
            html_fragment=(
                '<table role="presentation" width="100%"><tr><td style="background-color:#FFFFFF;color:#EEEEEE;">'
                '<img src="https://hallucinated.example.org/nonexistent.jpg" alt="Handcrafted Boots" />'
                "<p>Low contrast copy</p>"
                "</td></tr></table>"
            ),
            reasoning=BlockReasoning(why_copy="Hero message"),
        ),
    ]

    doc = compile_email_document(envelope, blocks, ds, version=1)

    assert "<script" not in doc.compiled_html.lower()
    assert "onclick" not in doc.compiled_html.lower()
    assert "javascript:" not in doc.compiled_html.lower()
    # Real asset preserved; hallucinated URL replaced with fallback card
    assert "https://brand.example.com/logo.png" in doc.compiled_html
    assert "hallucinated.example.org" not in doc.compiled_html
    assert "Handcrafted Boots" in doc.compiled_html
    assert doc.qa_report.broken_images_replaced == 1
    assert doc.qa_report.inline_css_applied is True
    # MSO ghost table and block metadata markers present
    assert "<!--[if mso]>" in doc.compiled_html
    assert 'data-block-id="hero"' in doc.compiled_html

    issue_codes = {i.code for i in doc.qa_report.issues}
    assert "UNSAFE_TAG_STRIPPED" in issue_codes
    assert "UNVERIFIED_IMAGE_REPLACED" in issue_codes
    assert "LOW_CONTRAST" in issue_codes
    assert "VOICE_EXCLAMATION_GUARD" in issue_codes


def test_compiler_preserves_dark_theme_meta_and_background() -> None:
    ds = _sample_design_system(dark=True)
    doc = compile_email_document(
        EmailEnvelope(subject_line="Night Drop"),
        [
            EmailBlock(
                block_id="hero-dark",
                block_type="hero",
                label="Hero",
                html_fragment='<table role="presentation" width="100%"><tr><td style="background-color:#0B0B0B;color:#F5F5F5;">Minimal tech</td></tr></table>',
            )
        ],
        ds,
    )
    assert '<meta name="color-scheme" content="dark"' in doc.compiled_html
    assert "#0B0B0B" in doc.compiled_html
