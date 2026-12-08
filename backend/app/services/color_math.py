"""Deterministic WCAG 2.1 color contrast, RGB/HEX conversion, and logo alpha-luminance utilities."""

from __future__ import annotations

import io
import re

from PIL import Image

from app.schemas.design_system import AssetVisualTone, normalize_hex

RGB_RE = re.compile(
    r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*([0-9.]+))?\s*\)"
)
SVG_COLOR_ATTR_RE = re.compile(
    r"""(?:fill|stroke|stop-color)\s*[:=]\s*["']?\s*(rgba?\([^)"']+\)|#[0-9a-fA-F]{3,6}\b|(?:white|black)\b)""",
    re.IGNORECASE,
)
SVG_DRAWABLE_SHAPE_RE = re.compile(
    r"<(?:path|polygon|polyline|rect|circle|ellipse|line|text|use)\b",
    re.IGNORECASE,
)


def rgb_string_to_hex(rgb_str: str) -> str | None:
    """Convert CSS rgb()/rgba() string to uppercase #RRGGBB; returns None if transparent."""
    if not rgb_str:
        return None
    s = rgb_str.strip()
    if s.startswith("#"):
        return normalize_hex(s)
    match = RGB_RE.match(s)
    if not match:
        return None
    r, g, b = int(match.group(1)), int(match.group(2)), int(match.group(3))
    alpha = float(match.group(4)) if match.group(4) is not None else 1.0
    if alpha < 0.15:
        return None
    r, g, b = max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))
    return f"#{r:02X}{g:02X}{b:02X}"


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = normalize_hex(hex_color)
    return int(cleaned[1:3], 16), int(cleaned[3:5], 16), int(cleaned[5:7], 16)


def relative_luminance(hex_color: str) -> float:
    """WCAG 2.1 relative luminance in [0.0, 1.0]."""
    r, g, b = hex_to_rgb(hex_color)

    def _channel(c: int) -> float:
        srgb = c / 255.0
        return srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4

    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    """WCAG 2.1 contrast ratio in [1.0, 21.0]."""
    l1 = relative_luminance(hex_a)
    l2 = relative_luminance(hex_b)
    lighter, darker = (l1, l2) if l1 >= l2 else (l2, l1)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def is_dark_color(hex_color: str) -> bool:
    return relative_luminance(hex_color) < 0.22


def pick_readable_text_color(bg_hex: str, light_choice: str = "#FFFFFF", dark_choice: str = "#111111") -> str:
    """Return whichever text color achieves higher WCAG contrast on bg_hex."""
    return (
        light_choice
        if contrast_ratio(light_choice, bg_hex) >= contrast_ratio(dark_choice, bg_hex)
        else dark_choice
    )


def classify_logo_bytes(raw_bytes: bytes, hint: str = "") -> AssetVisualTone | None:
    """Classify a logo image's foreground ink vs. alpha transparency without brand hardcoding.

    Inspects raw raster pixels (via Pillow RGBA) or SVG paint attributes to detect:
    - ``dark_on_transparent``: dark foreground pixels on a transparent canvas (invisible on dark headers)
    - ``light_on_transparent``: white/light foreground pixels on a transparent canvas (invisible on light headers)
    - ``opaque_or_mixed``: opaque backdrop or mid-luminance / multicolor mark safe on its own canvas
    """
    if not raw_bytes:
        return None

    head = raw_bytes[:512].lstrip()
    is_svg = (
        hint.lower().split("?")[0].endswith(".svg")
        or head.startswith(b"<svg")
        or (head.startswith(b"<?xml") and b"<svg" in raw_bytes[:2048].lower())
    )
    if is_svg:
        text = raw_bytes[:32768].decode("utf-8", errors="ignore")
        lums: list[float] = []
        for raw_c in SVG_COLOR_ATTR_RE.findall(text):
            low = raw_c.strip().lower()
            hx = (
                "#FFFFFF"
                if low == "white"
                else "#000000"
                if low == "black"
                else rgb_string_to_hex(raw_c)
            )
            if hx:
                lums.append(relative_luminance(hx))
        if not lums:
            # Unstyled SVG shapes default to black (#000000) fill on a transparent canvas
            return "dark_on_transparent" if SVG_DRAWABLE_SHAPE_RE.search(text) else None
        avg_lum = sum(lums) / len(lums)
        if avg_lum < 0.22:
            return "dark_on_transparent"
        if avg_lum > 0.72:
            return "light_on_transparent"
        return "opaque_or_mixed"

    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            rgba = opened.convert("RGBA")
            rgba.thumbnail((160, 160), Image.Resampling.BILINEAR)
            raw_rgba = rgba.tobytes()
    except Exception:
        return None

    pixel_count = len(raw_rgba) // 4
    if pixel_count <= 0:
        return None

    transparent_count = 0
    weighted_lum = 0.0
    total_weight = 0.0
    for idx in range(0, pixel_count * 4, 4):
        a = raw_rgba[idx + 3]
        if a < 128:
            transparent_count += 1
        if a < 64:
            continue
        r = raw_rgba[idx]
        g = raw_rgba[idx + 1]
        b = raw_rgba[idx + 2]
        weight = a / 255.0
        # Fast sRGB relative luminance per visible foreground pixel
        sr = (r / 255.0) / 12.92 if r <= 10 else (((r / 255.0) + 0.055) / 1.055) ** 2.4
        sg = (g / 255.0) / 12.92 if g <= 10 else (((g / 255.0) + 0.055) / 1.055) ** 2.4
        sb = (b / 255.0) / 12.92 if b <= 10 else (((b / 255.0) + 0.055) / 1.055) ** 2.4
        weighted_lum += (0.2126 * sr + 0.7152 * sg + 0.0722 * sb) * weight
        total_weight += weight

    if (transparent_count / pixel_count) < 0.12:
        return "opaque_or_mixed"

    if total_weight <= 0:
        return None

    mean_lum = weighted_lum / total_weight
    if mean_lum < 0.22:
        return "dark_on_transparent"
    if mean_lum > 0.72:
        return "light_on_transparent"
    return "opaque_or_mixed"
