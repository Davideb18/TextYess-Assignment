import io

from PIL import Image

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
from app.services.color_math import classify_logo_bytes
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


def test_logo_alpha_luminance_classification_and_compiler_guards() -> None:
    # 1. Dark ink transparent PNG -> dark_on_transparent
    dark_logo = Image.new("RGBA", (60, 20), (0, 0, 0, 0))
    for x in range(10, 50):
        for y in range(5, 15):
            dark_logo.putpixel((x, y), (12, 12, 14, 255))
    buf_dark = io.BytesIO()
    dark_logo.save(buf_dark, format="PNG")
    assert classify_logo_bytes(buf_dark.getvalue(), "logo.png") == "dark_on_transparent"

    # 2. White ink transparent PNG -> light_on_transparent
    light_logo = Image.new("RGBA", (60, 20), (0, 0, 0, 0))
    for x in range(10, 50):
        for y in range(5, 15):
            light_logo.putpixel((x, y), (250, 250, 252, 255))
    buf_light = io.BytesIO()
    light_logo.save(buf_light, format="PNG")
    assert classify_logo_bytes(buf_light.getvalue(), "logo-white.png") == "light_on_transparent"

    # 3. SVG classification (including rgb()/rgba() fills and unstyled non-path shapes)
    assert (
        classify_logo_bytes(b'<svg viewBox="0 0 20 20"><path fill="#FFFFFF" d="M0 0h10v10z"/></svg>', "mark.svg")
        == "light_on_transparent"
    )
    assert (
        classify_logo_bytes(
            b'<svg viewBox="0 0 20 20"><path fill="rgb(255, 255, 255)" d="M0 0h10v10z"/></svg>',
            "mark-rgb.svg",
        )
        == "light_on_transparent"
    )
    assert (
        classify_logo_bytes(b'<svg viewBox="0 0 20 20"><path d="M0 0h10v10z"/></svg>', "mark.svg")
        == "dark_on_transparent"
    )
    assert (
        classify_logo_bytes(b'<svg viewBox="0 0 20 20"><polygon points="0,0 10,0 5,10"/></svg>', "poly.svg")
        == "dark_on_transparent"
    )

    # 4. Compiler rescues dark transparent logo on dark header AND adds border to same-bg CTA
    ds = _sample_design_system(dark=True)
    ds.assets[0].visual_tone = "dark_on_transparent"
    doc = compile_email_document(
        EmailEnvelope(subject_line="Contrast Rescue"),
        [
            EmailBlock(
                block_id="header",
                block_type="header",
                label="Header",
                html_fragment=(
                    '<table role="presentation" width="100%"><tr>'
                    '<td style="background-color:#0B0B0B;padding:20px;">'
                    '<img src="https://brand.example.com/logo.png" alt="Logo" />'
                    '<a href="https://brand.example.com" style="background-color:#0B0B0B;color:#FFFFFF;padding:12px 24px;">Explore</a>'
                    "</td></tr></table>"
                ),
            )
        ],
        ds,
    )
    normalized_html = doc.compiled_html.lower().replace(": ", ":")
    assert "background-color:#f8fafc" in normalized_html
    assert "border:1.5px solid #ffffff" in normalized_html


def test_ancestor_contrast_detection_and_hash_anchor_no_blank_target() -> None:
    ds = _sample_design_system(dark=True)
    doc = compile_email_document(
        EmailEnvelope(subject_line="Ancestor Contrast"),
        [
            EmailBlock(
                block_id="body",
                block_type="body_copy",
                label="Body",
                html_fragment=(
                    '<table role="presentation" width="100%"><tr>'
                    '<td style="background-color:#0B0B0B;padding:24px;">'
                    '<p style="color:#181818;font-size:15px;">Unreadable dark paragraph on dark cell</p>'
                    '<a href="#unsubscribe" style="color:#A0A0A0;">Unsubscribe</a>'
                    '<a href="https://brand.example.com/shop" style="color:#FFFFFF;">Shop</a>'
                    "</td></tr></table>"
                ),
            )
        ],
        ds,
    )
    assert doc.qa_report.min_contrast_ratio is not None
    assert doc.qa_report.min_contrast_ratio < 2.0
    assert any(i.code == "LOW_CONTRAST" for i in doc.qa_report.issues)
    assert 'href="#unsubscribe"' in doc.compiled_html
    # Placeholder hash links must not open duplicate SPA tabs via target="_blank"
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(doc.compiled_html, "lxml")
    unsub_a = soup.find("a", attrs={"href": "#unsubscribe"})
    shop_a = soup.find("a", attrs={"href": "https://brand.example.com/shop"})
    assert unsub_a is not None and unsub_a.get("target") is None
    assert shop_a is not None and shop_a.get("target") == "_blank"


def test_cdn_query_variation_snaps_to_verified_asset_while_blocking_ambiguous_and_fake() -> None:
    ds = _sample_design_system(dark=False)
    verified_cdn = "https://cdn.shop.example/files/sweater.jpg?crop=center&height=768&v=123&width=768"
    ds.assets.extend(
        [
            BrandAsset(
                asset_id="cdn_1",
                role="product",
                url=verified_cdn,
                alt_text="Knit sweater",
            ),
            BrandAsset(
                asset_id="dyn_1",
                role="product",
                url="https://cdn.shop.example/_next/image?url=%2Freal.jpg&w=640",
                alt_text="Dynamic proxy image",
            ),
        ]
    )
    doc = compile_email_document(
        EmailEnvelope(subject_line="CDN Snap"),
        [
            EmailBlock(
                block_id="hero-cdn",
                block_type="hero",
                label="Hero",
                html_fragment=(
                    '<table role="presentation" width="100%"><tr><td>'
                    '<img src="https://cdn.shop.example/files/sweater.jpg?width=600" alt="Sweater" />'
                    '<img src="https://cdn.shop.example/_next/image?url=%2Ffake.jpg&w=640" alt="ProxyFake" />'
                    '<img src="https://cdn.shop.example/files/hallucinated.jpg" alt="Fake" />'
                    "</td></tr></table>"
                ),
            )
        ],
        ds,
    )
    assert doc.qa_report.broken_images_replaced == 2
    assert "files/sweater.jpg?crop=center&amp;height=768&amp;v=123&amp;width=768" in doc.compiled_html
    assert "fake.jpg" not in doc.compiled_html
    assert "hallucinated.jpg" not in doc.compiled_html


def test_standalone_export_compresses_large_local_upload_into_data_uri(tmp_path, monkeypatch) -> None:
    import random

    from app.config import settings

    monkeypatch.setattr(settings, "uploads_dir", str(tmp_path))
    # Build a >300KB noisy PNG exceeding the 250KB fast-path threshold
    rng = random.Random(42)
    raw_pixels = bytes(rng.randrange(0, 256) for _ in range(420 * 420 * 3))
    big_img = Image.frombytes("RGB", (420, 420), raw_pixels)
    upload_path = tmp_path / "upload_large_photo.png"
    big_img.save(upload_path, format="PNG")
    assert upload_path.stat().st_size > 250 * 1024

    ds = _sample_design_system(dark=False)
    ds.assets.append(
        BrandAsset(
            asset_id="upload_big",
            role="hero",
            url="/api/assets/upload_large_photo.png",
            alt_text="Uploaded hero photo",
            source="uploaded_image",
        )
    )
    doc = compile_email_document(
        EmailEnvelope(subject_line="Large Upload Export"),
        [
            EmailBlock(
                block_id="hero-upload",
                block_type="hero",
                label="Hero",
                html_fragment=(
                    '<table role="presentation" width="100%"><tr><td>'
                    '<img src="/api/assets/upload_large_photo.png" alt="Hero" />'
                    "</td></tr></table>"
                ),
            )
        ],
        ds,
        standalone_export=True,
    )
    assert doc.qa_report.broken_images_replaced == 0
    assert "data:image/jpeg;base64," in doc.compiled_html
    assert "/api/assets/upload_large_photo.png" not in doc.compiled_html
