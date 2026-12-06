"""Deterministic WCAG 2.1 color contrast and RGB/HEX conversion utilities."""

from __future__ import annotations

import re

from app.schemas.design_system import normalize_hex

RGB_RE = re.compile(
    r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*([0-9.]+))?\s*\)"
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
