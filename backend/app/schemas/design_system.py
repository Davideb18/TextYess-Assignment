"""Structured Brand Design System schemas with source provenance and conflict tracking."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

SourceType = Literal[
    "user_override",
    "brand_guideline_pdf",
    "past_email_html",
    "uploaded_image",
    "live_website",
    "inferred",
]

# Explicit deterministic source precedence (higher integer wins).
SOURCE_PRECEDENCE: dict[SourceType, int] = {
    "user_override": 100,
    "brand_guideline_pdf": 80,
    "past_email_html": 60,
    "uploaded_image": 50,
    "live_website": 40,
    "inferred": 10,
}

HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def normalize_hex(value: str, fallback: str = "#111111") -> str:
    raw = (value or "").strip()
    if not raw:
        return fallback
    if not raw.startswith("#"):
        raw = f"#{raw}"
    if not HEX_RE.match(raw):
        return fallback
    if len(raw) == 4:
        raw = "#" + "".join(ch * 2 for ch in raw[1:])
    return raw.upper()


class ColorToken(BaseModel):
    hex: str
    usage_note: str = ""
    source: SourceType = "live_website"

    @field_validator("hex", mode="before")
    @classmethod
    def _clean_hex(cls, v: str) -> str:
        return normalize_hex(str(v))


class PaletteSpec(BaseModel):
    theme_mode: Literal["light", "dark", "mixed"] = "light"
    background: ColorToken
    surface: ColorToken
    primary: ColorToken
    secondary: ColorToken
    accent: ColorToken
    text_primary: ColorToken
    text_muted: ColorToken
    cta_background: ColorToken
    cta_text: ColorToken
    border: ColorToken


class TypographySpec(BaseModel):
    heading_font: str
    body_font: str
    web_font_import_url: Optional[str] = None
    email_safe_heading_stack: str = "Georgia, 'Times New Roman', serif"
    email_safe_body_stack: str = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif"
    heading_weight: str = "600"
    heading_case: Literal["none", "uppercase", "capitalize"] = "none"
    base_size_px: int = Field(default=16, ge=12, le=22)
    line_height: float = Field(default=1.55, ge=1.1, le=2.2)
    source: SourceType = "live_website"


class ButtonStyleSpec(BaseModel):
    border_radius_px: int = Field(default=4, ge=0, le=50)
    padding_v_px: int = Field(default=14, ge=6, le=32)
    padding_h_px: int = Field(default=28, ge=12, le=64)
    text_transform: Literal["none", "uppercase", "capitalize"] = "none"
    font_weight: str = "600"
    letter_spacing_px: float = Field(default=0.0, ge=0.0, le=4.0)
    border_width_px: int = Field(default=0, ge=0, le=4)
    source: SourceType = "live_website"


class LayoutStyleSpec(BaseModel):
    email_width_px: int = Field(default=600, ge=540, le=680)
    density: Literal["airy", "balanced", "compact"] = "balanced"
    card_radius_px: int = Field(default=0, ge=0, le=32)
    visual_style_summary: str = ""
    header_style: Literal["centered_logo", "left_logo_nav", "minimal_wordmark"] = "centered_logo"
    footer_notes: str = ""


class VoiceProfile(BaseModel):
    primary_language: str = "en"
    formality: Literal["informal_tu", "formal_lei_vous", "neutral"] = "neutral"
    persona_summary: str
    tone_pillars: list[str] = Field(default_factory=list)
    preferred_vocabulary: list[str] = Field(default_factory=list)
    forbidden_patterns: list[str] = Field(default_factory=list)
    real_copy_examples: list[str] = Field(default_factory=list)
    cta_style_examples: list[str] = Field(default_factory=list)
    emoji_policy: Literal["never", "sparingly", "frequent"] = "sparingly"
    exclamation_policy: Literal["never", "sparingly", "frequent"] = "sparingly"
    source: SourceType = "live_website"


class SourceConflict(BaseModel):
    conflict_id: str
    field_path: str
    winning_source: SourceType
    winning_value: str
    overridden_source: SourceType
    overridden_value: str
    explanation: str
    resolved_by_user: bool = False


class BrandAsset(BaseModel):
    asset_id: str
    role: Literal["logo", "hero", "product", "lifestyle", "other"] = "other"
    url: str
    alt_text: str = ""
    width: Optional[int] = None
    height: Optional[int] = None
    source: SourceType = "live_website"
    verified: bool = True


class LearnedPreference(BaseModel):
    pref_id: str
    rule: str
    category: Literal["copy", "visual", "structure", "subject", "cta"] = "copy"
    learned_from_prompt: str = ""
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class SourceDocumentSummary(BaseModel):
    filename: str
    doc_type: Literal["brand_guideline_pdf", "past_email_html", "uploaded_image"]
    size_bytes: int
    summary: str = ""


class DesignSystemDraft(BaseModel):
    """Schema passed directly to Gemini Interactions API response_format.

    Kept free of server-generated metadata (UUIDs, timestamps, verified assets,
    learned preferences) so structured output stays compact and reliable.
    """

    brand_name: str
    tagline: str = ""
    industry: str = "E-commerce"
    brand_summary: str
    palette: PaletteSpec
    typography: TypographySpec
    button_style: ButtonStyleSpec
    layout: LayoutStyleSpec
    voice: VoiceProfile
    conflicts: list[SourceConflict] = Field(default_factory=list)
    confidence_level: Literal["high", "medium", "low"] = "high"
    confidence_notes: str = ""
    suggested_prompts: list[str] = Field(default_factory=list)


class DesignSystem(DesignSystemDraft):
    """Canonical persisted Design System artifact read by Studio and editable in Setup."""

    brand_id: str
    website_url: str
    assets: list[BrandAsset] = Field(default_factory=list)
    navigation_links: list[dict[str, str]] = Field(default_factory=list)
    source_documents: list[SourceDocumentSummary] = Field(default_factory=list)
    learned_preferences: list[LearnedPreference] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    wcag_body_contrast: float = 0.0
    wcag_cta_contrast: float = 0.0
    extraction_cost_usd: float = 0.0
    extraction_tokens: int = 0
    extraction_model: str = "gemini-4-hydrogen"
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class DesignSystemPatchRequest(BaseModel):
    """Editable subset of DesignSystem updatable by the user before Studio."""

    brand_name: Optional[str] = None
    tagline: Optional[str] = None
    brand_summary: Optional[str] = None
    palette: Optional[PaletteSpec] = None
    typography: Optional[TypographySpec] = None
    button_style: Optional[ButtonStyleSpec] = None
    layout: Optional[LayoutStyleSpec] = None
    voice: Optional[VoiceProfile] = None
    conflicts: Optional[list[SourceConflict]] = None
