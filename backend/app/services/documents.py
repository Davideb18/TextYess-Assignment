"""Multi-format brand document ingestion: PDF guidelines, past HTML/EML emails, and images."""

from __future__ import annotations

import base64
import email
import io
import re
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional

from bs4 import BeautifulSoup
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader

from app.config import settings
from app.schemas.design_system import BrandAsset, SourceDocumentSummary
from app.services.color_math import rgb_string_to_hex

HEX_INLINE_RE = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
RGB_INLINE_RE = re.compile(r"rgba?\([^)]+\)")
FONT_FAMILY_RE = re.compile(r"font-family\s*:\s*([^;\"']+)", re.IGNORECASE)
BORDER_RADIUS_RE = re.compile(r"border-radius\s*:\s*(\d+)px", re.IGNORECASE)


@dataclass
class ParsedDocument:
    filename: str
    doc_type: Literal["brand_guideline_pdf", "past_email_html", "uploaded_image"]
    mime_type: str
    size_bytes: int
    raw_bytes: bytes = b""
    extracted_text: str = ""
    extracted_styles: dict = field(default_factory=dict)
    asset: Optional[BrandAsset] = None
    image_b64: Optional[str] = None

    def to_summary(self) -> SourceDocumentSummary:
        if self.doc_type == "brand_guideline_pdf":
            pages = self.extracted_styles.get("page_count", 0)
            summary = f"PDF brand guideline ({pages} page{'s' if pages != 1 else ''})"
        elif self.doc_type == "past_email_html":
            colors = self.extracted_styles.get("top_colors", [])[:4]
            summary = f"Past HTML email ({len(colors)} dominant colors, width={self.extracted_styles.get('email_width_px', 'unknown')}px)"
        else:
            w = self.asset.width if self.asset else None
            h = self.asset.height if self.asset else None
            summary = f"Uploaded brand image ({w}x{h})" if w and h else "Uploaded brand image"
        return SourceDocumentSummary(
            filename=self.filename,
            doc_type=self.doc_type,
            size_bytes=self.size_bytes,
            summary=summary,
        )


def _extract_html_from_eml(raw_bytes: bytes) -> tuple[str, str]:
    msg = email.message_from_bytes(raw_bytes)
    subject = str(msg.get("Subject", "")).strip()
    html_parts: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    html_parts.append(payload.decode(charset, errors="replace"))
    elif msg.get_content_type() == "text/html":
        payload = msg.get_payload(decode=True)
        if payload:
            html_parts.append(payload.decode(msg.get_content_charset() or "utf-8", errors="replace"))
    html = "\n".join(html_parts) if html_parts else raw_bytes.decode("utf-8", errors="replace")
    return subject, html


def parse_past_email_html(filename: str, raw_bytes: bytes) -> ParsedDocument:
    if len(raw_bytes) > settings.max_html_bytes:
        raise ValueError(f"HTML/EML file '{filename}' exceeds {settings.max_html_bytes // (1024 * 1024)}MB limit.")

    subject = ""
    if filename.lower().endswith(".eml"):
        subject, html = _extract_html_from_eml(raw_bytes)
    else:
        html = raw_bytes.decode("utf-8", errors="replace")

    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "noscript"]):
        tag.decompose()

    colors: Counter[str] = Counter()
    fonts: Counter[str] = Counter()
    radii: Counter[int] = Counter()
    widths: Counter[int] = Counter()
    ctas: list[dict[str, str]] = []

    for el in soup.find_all(True):
        style = str(el.get("style", ""))
        if style:
            for hx in HEX_INLINE_RE.findall(style):
                colors[hx.upper()] += 1
            for rgb in RGB_INLINE_RE.findall(style):
                converted = rgb_string_to_hex(rgb)
                if converted:
                    colors[converted] += 1
            for ff in FONT_FAMILY_RE.findall(style):
                fonts[ff.strip()] += 1
            for rad in BORDER_RADIUS_RE.findall(style):
                radii[int(rad)] += 1

        if el.name == "table" and el.get("width"):
            try:
                w = int(str(el.get("width")).replace("px", "").strip())
                if 480 <= w <= 720:
                    widths[w] += 1
            except ValueError:
                pass

        if el.name == "a":
            label = " ".join(el.get_text(" ", strip=True).split())
            if label and 2 <= len(label) <= 45 and ("background" in style.lower() or "padding" in style.lower()):
                ctas.append({"label": label, "style": style[:240]})

    visible_text = " ".join(soup.get_text(" ", strip=True).split())[:4500]
    styles = {
        "subject_header": subject,
        "email_width_px": widths.most_common(1)[0][0] if widths else 600,
        "top_colors": [c for c, _ in colors.most_common(10)],
        "top_font_stacks": [f for f, _ in fonts.most_common(6)],
        "common_button_radius_px": radii.most_common(1)[0][0] if radii else None,
        "cta_examples": ctas[:6],
    }

    return ParsedDocument(
        filename=filename,
        doc_type="past_email_html",
        mime_type="text/html",
        size_bytes=len(raw_bytes),
        raw_bytes=raw_bytes,
        extracted_text=visible_text,
        extracted_styles=styles,
    )


def parse_brand_pdf(filename: str, raw_bytes: bytes) -> ParsedDocument:
    if len(raw_bytes) > settings.max_pdf_bytes:
        raise ValueError(f"PDF '{filename}' exceeds {settings.max_pdf_bytes // (1024 * 1024)}MB limit.")

    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise ValueError(f"Could not read PDF '{filename}': file appears corrupted or encrypted.") from exc

    page_count = len(reader.pages)
    extracted_chunks: list[str] = []
    for idx, page in enumerate(reader.pages[:20]):
        try:
            text = (page.extract_text() or "").strip()
            if text:
                extracted_chunks.append(f"[Page {idx + 1}]\n{text}")
        except Exception:
            continue

    combined_text = "\n\n".join(extracted_chunks)[:14000]
    hex_mentions = list(dict.fromkeys(h.upper() for h in HEX_INLINE_RE.findall(combined_text)))[:16]

    return ParsedDocument(
        filename=filename,
        doc_type="brand_guideline_pdf",
        mime_type="application/pdf",
        size_bytes=len(raw_bytes),
        raw_bytes=raw_bytes,
        extracted_text=combined_text,
        extracted_styles={
            "page_count": page_count,
            "hex_codes_found_in_text": hex_mentions,
        },
    )


def parse_brand_image(
    filename: str,
    raw_bytes: bytes,
    *,
    uploads_dir: Optional[str] = None,
) -> ParsedDocument:
    if len(raw_bytes) > settings.max_image_bytes:
        raise ValueError(f"Image '{filename}' exceeds {settings.max_image_bytes // (1024 * 1024)}MB limit.")

    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.verify()
        img = Image.open(io.BytesIO(raw_bytes))
    except (UnidentifiedImageError, Exception) as exc:
        raise ValueError(f"Uploaded file '{filename}' is not a valid PNG, JPEG, or WebP image.") from exc

    width, height = img.size
    fmt = (img.format or "PNG").upper()
    ext_map = {"PNG": ".png", "JPEG": ".jpg", "JPG": ".jpg", "WEBP": ".webp"}
    mime_map = {"PNG": "image/png", "JPEG": "image/jpeg", "JPG": "image/jpeg", "WEBP": "image/webp"}
    ext = ext_map.get(fmt, ".png")
    mime_type = mime_map.get(fmt, "image/png")

    # Persist local copy so email preview can reference it cleanly
    target_dir = Path(uploads_dir or settings.uploads_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    asset_id = f"upload_{uuid.uuid4().hex[:10]}"
    stored_name = f"{asset_id}{ext}"
    (target_dir / stored_name).write_bytes(raw_bytes)

    # Resize down copy only for multimodal token efficiency if very large
    analysis_img = img.convert("RGB") if fmt in ("JPEG", "JPG") else img.convert("RGBA")
    if max(analysis_img.size) > 1400:
        analysis_img.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    out_fmt = "JPEG" if fmt in ("JPEG", "JPG") else "PNG"
    analysis_img.save(buf, format=out_fmt, quality=85)
    image_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    lower_name = filename.lower()
    role: Literal["logo", "hero", "product", "lifestyle", "other"] = (
        "logo"
        if "logo" in lower_name or "mark" in lower_name
        else "hero"
        if "hero" in lower_name or "banner" in lower_name
        else "product"
    )

    asset = BrandAsset(
        asset_id=asset_id,
        role=role,
        url=f"/api/assets/{stored_name}",
        alt_text=Path(filename).stem.replace("-", " ").replace("_", " ").strip(),
        width=width,
        height=height,
        source="uploaded_image",
        verified=True,
    )

    return ParsedDocument(
        filename=filename,
        doc_type="uploaded_image",
        mime_type="image/jpeg" if out_fmt == "JPEG" else "image/png",
        size_bytes=len(raw_bytes),
        raw_bytes=raw_bytes,
        asset=asset,
        image_b64=image_b64,
    )


def parse_uploaded_file(
    filename: str,
    content_type: Optional[str],
    raw_bytes: bytes,
    *,
    uploads_dir: Optional[str] = None,
) -> ParsedDocument:
    lower = (filename or "").lower()
    ctype = (content_type or "").lower()

    if lower.endswith(".pdf") or ctype == "application/pdf":
        return parse_brand_pdf(filename, raw_bytes)
    if lower.endswith((".html", ".htm", ".eml")) or ctype in ("text/html", "message/rfc822"):
        return parse_past_email_html(filename, raw_bytes)
    if lower.endswith((".png", ".jpg", ".jpeg", ".webp")) or ctype.startswith("image/"):
        return parse_brand_image(filename, raw_bytes, uploads_dir=uploads_dir)

    raise ValueError(
        f"Unsupported file type '{filename}'. Accepted formats: PDF guidelines, HTML/EML past emails, and PNG/JPG/WebP images."
    )
