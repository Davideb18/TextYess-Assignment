"""Deterministic 600px email-client-safe HTML compiler, CSS inliner, sanitizer, and QA checker."""

from __future__ import annotations

import base64
import html as html_lib
import io
import mimetypes
import re
from pathlib import Path
from urllib.parse import urlsplit

import css_inline
from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from PIL import Image

from app.config import settings
from app.schemas.design_system import BrandAsset, DesignSystem
from app.schemas.email_document import EmailBlock, EmailDocument, EmailEnvelope, QAIssue, QAReport
from app.services.color_math import contrast_ratio, relative_luminance, rgb_string_to_hex

DANGEROUS_TAGS = {"script", "iframe", "object", "embed", "form", "input", "textarea", "select", "applet"}
STYLE_COLOR_RE = re.compile(r"(?<![a-zA-Z-])color\s*:\s*([^;\"']+)", re.IGNORECASE)
STYLE_BG_RE = re.compile(r"background(?:-color)?\s*:\s*([^;\"']+)", re.IGNORECASE)
STYLE_FONT_SIZE_RE = re.compile(r"font-size\s*:\s*([0-9.]+)\s*px", re.IGNORECASE)
STYLE_FONT_WEIGHT_RE = re.compile(r"font-weight\s*:\s*([a-zA-Z0-9]+)", re.IGNORECASE)
GMAIL_CLIP_LIMIT_BYTES = 102 * 1024


def _parse_css_color(raw: str) -> str | None:
    if not raw:
        return None
    stripped = raw.strip()
    token = stripped.split()[0].strip().rstrip(",")
    if token.startswith("#"):
        return rgb_string_to_hex(token)
    if token.lower().startswith("rgb"):
        rgb_m = re.search(r"rgba?\([^)]+\)", stripped, re.IGNORECASE)
        return rgb_string_to_hex(rgb_m.group(0)) if rgb_m else None
    hex_in_grad = re.search(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b", stripped)
    if hex_in_grad:
        return rgb_string_to_hex(hex_in_grad.group(0))
    return None


_IMAGE_PATH_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".svg")


def _canonical_asset_path_key(url: str) -> tuple[str, str, str] | None:
    cleaned = html_lib.unescape(url or "").strip()
    if not cleaned:
        return None
    parts = urlsplit(cleaned)
    clean_path = parts.path.rstrip("/")
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc or not clean_path:
        return None
    if not clean_path.lower().endswith(_IMAGE_PATH_EXTS):
        return None
    return (parts.scheme.lower(), parts.netloc.lower(), clean_path)


def _build_asset_lookup(
    ds: DesignSystem,
) -> tuple[dict[str, BrandAsset], dict[tuple[str, str, str], BrandAsset]]:
    exact: dict[str, BrandAsset] = {}
    by_path: dict[tuple[str, str, str], BrandAsset | None] = {}
    for asset in ds.assets:
        url = html_lib.unescape(asset.url or "").strip()
        if not url:
            continue
        exact[url] = asset
        exact[url.rstrip("/")] = asset
        pkey = _canonical_asset_path_key(url)
        if pkey is not None:
            if pkey not in by_path:
                by_path[pkey] = asset
            elif by_path[pkey] is not None and by_path[pkey].url != asset.url:
                # Multiple distinct assets share the same path (e.g. /img.php?id=1 vs ?id=2):
                # require exact query-string match to avoid cross-swapping images.
                by_path[pkey] = None
    unique_by_path = {k: v for k, v in by_path.items() if v is not None}
    return exact, unique_by_path


def _resolve_effective_bg_hex(el: Tag, fallback_bg: str, *, include_self: bool = True) -> str:
    node: Tag | None = el if include_self else (el.parent if isinstance(el.parent, Tag) else None)
    while isinstance(node, Tag) and node.name not in ("[document]", "html", "body"):
        style_str = str(node.get("style", ""))
        if style_str:
            for bg_m in STYLE_BG_RE.finditer(style_str):
                parsed = _parse_css_color(bg_m.group(1))
                if parsed:
                    return parsed
        bgcolor_attr = str(node.get("bgcolor", "")).strip()
        if bgcolor_attr:
            parsed_attr = _parse_css_color(bgcolor_attr)
            if parsed_attr:
                return parsed_attr
        node = node.parent if isinstance(node.parent, Tag) else None
    return fallback_bg


def _resolve_effective_fg_hex(el: Tag, fallback_fg: str) -> str:
    node: Tag | None = el
    while isinstance(node, Tag) and node.name not in ("[document]", "html", "body"):
        style_str = str(node.get("style", ""))
        if style_str:
            fg_m = STYLE_COLOR_RE.search(style_str)
            if fg_m:
                parsed = _parse_css_color(fg_m.group(1))
                if parsed:
                    return parsed
        node = node.parent if isinstance(node.parent, Tag) else None
    return fallback_fg


def _is_large_wcag_text(el: Tag) -> bool:
    size_px: float | None = None
    is_bold = el.name in ("h1", "h2", "h3", "strong", "b")
    node: Tag | None = el
    while isinstance(node, Tag) and node.name not in ("[document]", "html", "body"):
        style_str = str(node.get("style", ""))
        if style_str:
            if size_px is None:
                sm = STYLE_FONT_SIZE_RE.search(style_str)
                if sm:
                    try:
                        size_px = float(sm.group(1))
                    except ValueError:
                        pass
            wm = STYLE_FONT_WEIGHT_RE.search(style_str)
            if wm:
                w_raw = wm.group(1).strip().lower()
                if w_raw in ("bold", "bolder") or (w_raw.isdigit() and int(w_raw) >= 600):
                    is_bold = True
        node = node.parent if isinstance(node.parent, Tag) else None
    if size_px is None:
        size_px = 28.0 if el.name == "h1" else 22.0 if el.name == "h2" else 16.0
    return size_px >= 24.0 or (is_bold and size_px >= 18.5)


def _inline_local_upload_as_data_uri(url: str) -> str | None:
    if not url.startswith("/api/assets/"):
        return None
    filename = url.removeprefix("/api/assets/").strip("/")
    if "/" in filename or "\\" in filename or ".." in filename:
        return None
    uploads_root = Path(settings.uploads_dir).resolve()
    try:
        file_path = (uploads_root / filename).resolve()
    except (OSError, ValueError):
        return None
    if not file_path.is_relative_to(uploads_root) or not file_path.is_file():
        return None
    data = file_path.read_bytes()
    if len(data) <= 250 * 1024:
        mime, _ = mimetypes.guess_type(str(file_path))
        mime = mime or "image/png"
        return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"

    # Downscale large uploaded photos so standalone .html exports and headless render QA never break
    try:
        with Image.open(io.BytesIO(data)) as opened:
            has_alpha = opened.mode in ("RGBA", "LA") or (
                opened.mode == "P" and "transparency" in opened.info
            )
            if has_alpha:
                rgba = opened.convert("RGBA")
                rgba.thumbnail((640, 960), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                rgba.save(buf, format="PNG", optimize=True)
                if buf.tell() <= 350 * 1024:
                    return f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
                # Flatten large transparent photo onto white JPEG if PNG still exceeds email-safe inline budget
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[3])
                rgb = bg
            else:
                rgb = opened.convert("RGB")
                rgb.thumbnail((640, 960), Image.Resampling.LANCZOS)

            for quality in (78, 62, 48):
                buf = io.BytesIO()
                rgb.save(buf, format="JPEG", quality=quality, optimize=True)
                if buf.tell() <= 250 * 1024 or quality == 48:
                    return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
    except Exception:
        return None
    return None


def _make_typographic_fallback_card(soup: BeautifulSoup, alt_text: str, ds: DesignSystem) -> Tag:
    caption = (alt_text or ds.brand_name).strip()[:120]
    table = soup.new_tag(
        "table",
        attrs={
            "role": "presentation",
            "width": "100%",
            "cellpadding": "0",
            "cellspacing": "0",
            "border": "0",
            "style": (
                f"background-color:{ds.palette.surface.hex};"
                f"border:1px solid {ds.palette.border.hex};"
                f"border-radius:{ds.layout.card_radius_px}px;"
            ),
        },
    )
    tr = soup.new_tag("tr")
    td = soup.new_tag(
        "td",
        attrs={
            "align": "center",
            "style": (
                f"padding:28px 20px;font-family:{ds.typography.email_safe_heading_stack};"
                f"font-size:15px;color:{ds.palette.text_muted.hex};letter-spacing:0.5px;"
            ),
        },
    )
    td.string = caption
    tr.append(td)
    table.append(tr)
    return table


def sanitize_and_harden_block(
    block: EmailBlock,
    ds: DesignSystem,
    *,
    standalone_export: bool = False,
) -> tuple[str, list[QAIssue], int, float | None]:
    """Sanitize a single block HTML fragment, enforce verified assets, and inspect contrast."""
    issues: list[QAIssue] = []
    broken_replaced = 0
    min_contrast: float | None = None
    seen_low_contrast: set[tuple[str, str]] = set()
    verified_exact, verified_by_path = _build_asset_lookup(ds)
    default_link_fg = (
        ds.palette.primary.hex
        if contrast_ratio(ds.palette.primary.hex, ds.palette.background.hex) >= 4.5
        else ds.palette.text_primary.hex
    )

    soup = BeautifulSoup(block.html_fragment or "", "lxml")
    body = soup.body if soup.body else soup

    # Remove executable or unsafe elements
    for tag in body.find_all(list(DANGEROUS_TAGS)):
        tag.decompose()
        issues.append(
            QAIssue(
                severity="warning",
                code="UNSAFE_TAG_STRIPPED",
                block_id=block.block_id,
                message=f"Stripped disallowed <{tag.name}> tag from block '{block.block_id}'.",
            )
        )

    for comment in body.find_all(string=lambda t: isinstance(t, Comment)):
        # Keep Outlook MSO conditional comments only
        if not str(comment).strip().lower().startswith(("[if mso", "[endif", "[if !mso")):
            comment.extract()

    for el in list(body.find_all(True)):
        # Remove inline JS event handlers
        for attr in list(el.attrs.keys()):
            if attr.lower().startswith("on"):
                del el.attrs[attr]

        # Harden links
        if el.name == "a":
            href = str(el.get("href", "")).strip()
            lower_href = href.lower()
            if not href or lower_href.startswith(("javascript:", "vbscript:", "data:")):
                el["href"] = ds.website_url
            elif href == "#":
                text_lower = el.get_text(" ", strip=True).lower()
                unsub_markers = ("unsub", "disiscriv", "désinscr", "desinscr", "abmeld", "baja", "cancelar")
                if not any(m in text_lower for m in unsub_markers):
                    el["href"] = ds.website_url
            final_href = str(el.get("href", "")).strip()
            if final_href.startswith("#"):
                el.attrs.pop("target", None)
                el.attrs.pop("rel", None)
            else:
                el["target"] = "_blank"
                el["rel"] = "noopener noreferrer"

            # Ensure button-styled <a> links whose fill blends into the surrounding background keep a crisp border
            a_style = str(el.get("style", "")).strip()
            if a_style and "padding" in a_style.lower() and "border:" not in a_style.lower():
                parent_style = str(el.parent.get("style", "")) if isinstance(el.parent, Tag) else ""
                if "border:" not in parent_style.lower():
                    a_bg_m = STYLE_BG_RE.search(a_style)
                    a_bg_hex = _parse_css_color(a_bg_m.group(1)) if a_bg_m else None
                    if a_bg_hex:
                        surrounding_bg = _resolve_effective_bg_hex(
                            el, ds.palette.background.hex, include_self=False
                        )
                        if contrast_ratio(a_bg_hex, surrounding_bg) < 1.4:
                            a_fg_m = STYLE_COLOR_RE.search(a_style)
                            border_hex = (
                                (_parse_css_color(a_fg_m.group(1)) if a_fg_m else None)
                                or ds.palette.cta_text.hex
                            )
                            sep = ";" if not a_style.endswith(";") else ""
                            el["style"] = f"{a_style}{sep}border:1.5px solid {border_hex};"

        # Verify every <img> against the brand's real asset catalog
        if el.name == "img":
            raw_src = str(el.get("src", "")).strip()
            src = html_lib.unescape(raw_src).strip()
            alt = str(el.get("alt", "")).strip()
            is_data = src.startswith("data:image/")
            matched_asset = verified_exact.get(src) or verified_exact.get(src.rstrip("/"))
            if matched_asset is None and not is_data:
                pkey = _canonical_asset_path_key(src)
                if pkey is not None:
                    matched_asset = verified_by_path.get(pkey)
            is_verified = (matched_asset is not None) or is_data

            if not is_verified:
                broken_replaced += 1
                issues.append(
                    QAIssue(
                        severity="warning",
                        code="UNVERIFIED_IMAGE_REPLACED",
                        block_id=block.block_id,
                        message=(
                            f"Replaced unverified image URL '{src[:80]}' in block '{block.block_id}' "
                            "with a branded typographic fallback to prevent broken inbox images."
                        ),
                    )
                )
                fallback_card = _make_typographic_fallback_card(soup, alt, ds)
                el.replace_with(fallback_card)
                continue

            if matched_asset is not None:
                # Snap any CDN query-param variation or entity-escaped URL back to the exact verified URL.
                canonical_url = html_lib.unescape(matched_asset.url).strip()
                el["src"] = canonical_url
                src = canonical_url

            if standalone_export and src.startswith("/api/assets/"):
                inlined = _inline_local_upload_as_data_uri(src)
                if inlined:
                    el["src"] = inlined

            el["border"] = "0"
            if el.get("width"):
                try:
                    w_val = int(str(el.get("width")).replace("px", "").strip())
                    if w_val > 320:
                        el["style"] = f"width:100%;max-width:{w_val}px;{str(el.get('style', ''))}"
                except ValueError:
                    pass
            existing_style = str(el.get("style", "")).strip()
            additions = []
            if "display:" not in existing_style.lower():
                additions.append("display:block")
            if "max-width:" not in existing_style.lower():
                additions.append("max-width:100%")
            if "height:" not in existing_style.lower():
                additions.append("height:auto")

            # Deterministic logo polarity guard: rescue dark transparent logos on dark headers
            # (and white transparent logos on light headers) across all email clients including Outlook.
            if matched_asset and matched_asset.visual_tone in (
                "dark_on_transparent",
                "light_on_transparent",
            ):
                effective_bg = _resolve_effective_bg_hex(el, ds.palette.background.hex)
                bg_lum = relative_luminance(effective_bg)
                needs_light_pill = (
                    matched_asset.visual_tone == "dark_on_transparent" and bg_lum < 0.22
                )
                needs_dark_pill = (
                    matched_asset.visual_tone == "light_on_transparent" and bg_lum > 0.72
                )
                if needs_light_pill or needs_dark_pill:
                    pill_bg = "#F8FAFC" if needs_light_pill else "#141414"
                    additions.append(f"background-color:{pill_bg}")
                    if "padding" not in existing_style.lower():
                        additions.append("padding:6px 14px")
                    if "border-radius" not in existing_style.lower():
                        additions.append("border-radius:6px")

            if additions:
                sep = ";" if existing_style and not existing_style.endswith(";") else ""
                el["style"] = f"{existing_style}{sep}{';'.join(additions)};"

        # Deterministic ancestor-aware WCAG contrast check across direct text nodes
        has_direct_text = any(
            isinstance(child, NavigableString)
            and not isinstance(child, Comment)
            and child.strip()
            for child in el.children
        )
        style_str = str(el.get("style", ""))
        has_explicit_pair = bool(
            style_str
            and el.get_text(strip=True)
            and STYLE_COLOR_RE.search(style_str)
            and STYLE_BG_RE.search(style_str)
        )
        if has_direct_text or has_explicit_pair:
            fallback_fg = (
                default_link_fg
                if el.name == "a" or el.find_parent("a") is not None
                else ds.palette.text_primary.hex
            )
            fg_hex = _resolve_effective_fg_hex(el, fallback_fg)
            bg_hex = _resolve_effective_bg_hex(el, ds.palette.background.hex)
            if fg_hex and bg_hex:
                ratio = contrast_ratio(fg_hex, bg_hex)
                min_contrast = ratio if min_contrast is None else min(min_contrast, ratio)
                min_required = 3.0 if _is_large_wcag_text(el) else 4.5
                if ratio < min_required and (fg_hex, bg_hex) not in seen_low_contrast:
                    seen_low_contrast.add((fg_hex, bg_hex))
                    issues.append(
                        QAIssue(
                            severity="warning",
                            code="LOW_CONTRAST",
                            block_id=block.block_id,
                            message=(
                                f"Contrast {ratio}:1 ({fg_hex} on {bg_hex}) in '{block.block_id}' "
                                f"is below WCAG AA ({min_required}:1)."
                            ),
                        )
                    )

    cleaned_html = "".join(str(child) for child in body.contents).strip()

    # Ensure every block sits inside a clean 100% presentation table
    if cleaned_html and not cleaned_html.lower().lstrip().startswith("<table"):
        cleaned_html = (
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
            f"<tr><td>{cleaned_html}</td></tr></table>"
        )

    return cleaned_html, issues, broken_replaced, min_contrast


def compile_email_document(
    envelope: EmailEnvelope,
    blocks: list[EmailBlock],
    ds: DesignSystem,
    *,
    version: int = 1,
    standalone_export: bool = False,
) -> EmailDocument:
    """Compile ordered EmailBlocks into a single 600px Outlook/Gmail/Apple-Mail-safe HTML email."""
    width = ds.layout.email_width_px or 600
    all_issues: list[QAIssue] = []
    total_broken_replaced = 0
    global_min_contrast: float | None = None
    rendered_rows: list[str] = []

    for block in blocks:
        sanitized, b_issues, replaced, b_min_contrast = sanitize_and_harden_block(
            block, ds, standalone_export=standalone_export
        )
        all_issues.extend(b_issues)
        total_broken_replaced += replaced
        if b_min_contrast is not None:
            global_min_contrast = (
                b_min_contrast
                if global_min_contrast is None
                else min(global_min_contrast, b_min_contrast)
            )

        safe_id = html_lib.escape(block.block_id, quote=True)
        safe_type = html_lib.escape(block.block_type, quote=True)
        safe_label = html_lib.escape(block.label, quote=True)
        rendered_rows.append(
            f'<tr><td class="email-block-cell" data-block-id="{safe_id}" '
            f'data-block-type="{safe_type}" data-block-label="{safe_label}" '
            f'style="padding:0;margin:0;">{sanitized}</td></tr>'
        )

    color_scheme = "dark" if ds.palette.theme_mode == "dark" else "light dark"
    web_font_tag = ""
    if ds.typography.web_font_import_url and ds.typography.web_font_import_url.startswith("https://"):
        safe_font_url = html_lib.escape(ds.typography.web_font_import_url, quote=True)
        web_font_tag = (
            f'<!--[if !mso]><!--><link rel="stylesheet" href="{safe_font_url}" /><!--<![endif]-->'
        )

    safe_subject = html_lib.escape(envelope.subject_line or ds.brand_name)
    safe_preheader = html_lib.escape(envelope.preheader_text or "")
    preheader_spacer = "&#847; &zwnj; &nbsp; " * 28

    default_link_color = (
        ds.palette.primary.hex
        if contrast_ratio(ds.palette.primary.hex, ds.palette.background.hex) >= 4.5
        else ds.palette.text_primary.hex
    )

    # Outer canvas slightly differentiated from inner email background on light themes
    outer_bg = (
        ds.palette.background.hex
        if ds.palette.theme_mode == "dark"
        else ds.palette.surface.hex
    )

    raw_html = f"""<!DOCTYPE html>
<html lang="{html_lib.escape(ds.voice.primary_language or 'en')}" xmlns="http://www.w3.org/1999/xhtml" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="X-UA-Compatible" content="IE=edge" />
  <meta name="x-apple-disable-message-reformatting" />
  <meta name="color-scheme" content="{color_scheme}" />
  <meta name="supported-color-schemes" content="{color_scheme}" />
  <title>{safe_subject}</title>
  {web_font_tag}
  <!--[if mso]>
  <noscript>
    <xml>
      <o:OfficeDocumentSettings>
        <o:PixelsPerInch>96</o:PixelsPerInch>
      </o:OfficeDocumentSettings>
    </xml>
  </noscript>
  <![endif]-->
  <style type="text/css">
    html, body {{
      margin: 0 !important;
      padding: 0 !important;
      width: 100% !important;
      background-color: {outer_bg};
      color: {ds.palette.text_primary.hex};
      font-family: {ds.typography.email_safe_body_stack};
      -webkit-text-size-adjust: 100%;
      -ms-text-size-adjust: 100%;
    }}
    table, td {{
      mso-table-lspace: 0pt !important;
      mso-table-rspace: 0pt !important;
      border-collapse: collapse !important;
    }}
    img {{
      -ms-interpolation-mode: bicubic;
      border: 0;
      outline: none;
      text-decoration: none;
    }}
    a {{
      color: {default_link_color};
    }}
    @media only screen and (max-width: 620px) {{
      .email-container {{
        width: 100% !important;
        max-width: 100% !important;
      }}
      .email-container table {{
        max-width: 100% !important;
      }}
      .email-container img {{
        max-width: 100% !important;
        height: auto !important;
      }}
      .stack-col, .stack-column {{
        display: block !important;
        width: 100% !important;
        max-width: 100% !important;
        box-sizing: border-box !important;
      }}
      .mobile-pad {{
        padding-left: 20px !important;
        padding-right: 20px !important;
      }}
    }}
  </style>
</head>
<body style="margin:0;padding:0;background-color:{outer_bg};color:{ds.palette.text_primary.hex};font-family:{ds.typography.email_safe_body_stack};">
  <div style="display:none;font-size:1px;line-height:1px;max-height:0px;max-width:0px;opacity:0;overflow:hidden;mso-hide:all;">
    {safe_preheader}{preheader_spacer}
  </div>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:{outer_bg};width:100%;">
    <tr>
      <td align="center" style="padding:20px 10px;">
        <!--[if mso]>
        <table role="presentation" align="center" border="0" cellspacing="0" cellpadding="0" width="{width}">
        <tr><td>
        <![endif]-->
        <table role="presentation" class="email-container" align="center" width="{width}" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:{width}px;margin:0 auto;background-color:{ds.palette.background.hex};border-collapse:collapse;">
          {''.join(rendered_rows)}
        </table>
        <!--[if mso]>
        </td></tr></table>
        <![endif]-->
      </td>
    </tr>
  </table>
</body>
</html>"""

    inline_ok = True
    try:
        compiled_html = css_inline.inline(
            raw_html,
            inline_style_tags=True,
            keep_style_tags=True,
            keep_at_rules=True,
            keep_link_tags=True,
            load_remote_stylesheets=False,
            resolve_css_variables=True,
        )
    except Exception as exc:
        inline_ok = False
        compiled_html = raw_html
        all_issues.append(
            QAIssue(
                severity="warning",
                code="CSS_INLINE_FALLBACK",
                message=f"CSS inliner fell back to raw inline styles: {exc}",
            )
        )

    # Voice guardrail checks (deterministic, excluding CSS rules inside <style>)
    qa_soup = BeautifulSoup(compiled_html, "lxml")
    for s_tag in qa_soup(["style", "script"]):
        s_tag.decompose()
    visible_text = qa_soup.get_text(" ", strip=True)
    if ds.voice.exclamation_policy == "never" and ("!" in envelope.subject_line or "!!" in visible_text):
        all_issues.append(
            QAIssue(
                severity="warning",
                code="VOICE_EXCLAMATION_GUARD",
                message="Brand voice forbids exclamation marks, but one appeared in the draft.",
            )
        )

    html_size = len(compiled_html.encode("utf-8"))
    if html_size > GMAIL_CLIP_LIMIT_BYTES:
        all_issues.append(
            QAIssue(
                severity="warning",
                code="GMAIL_CLIP_RISK",
                message=f"Compiled HTML is {html_size // 1024}KB (Gmail clips messages above 102KB).",
            )
        )

    has_errors = any(i.severity == "error" for i in all_issues)
    qa_report = QAReport(
        passed=not has_errors,
        email_width_px=width,
        inline_css_applied=inline_ok,
        broken_images_replaced=total_broken_replaced,
        min_contrast_ratio=global_min_contrast,
        issues=all_issues,
    )

    return EmailDocument(
        version=version,
        envelope=envelope,
        blocks=blocks,
        compiled_html=compiled_html,
        qa_report=qa_report,
    )
