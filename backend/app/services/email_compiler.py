"""Deterministic 600px email-client-safe HTML compiler, CSS inliner, sanitizer, and QA checker."""

from __future__ import annotations

import base64
import html as html_lib
import mimetypes
import re
from pathlib import Path

import css_inline
from bs4 import BeautifulSoup, Comment, Tag

from app.config import settings
from app.schemas.design_system import DesignSystem
from app.schemas.email_document import EmailBlock, EmailDocument, EmailEnvelope, QAIssue, QAReport
from app.services.color_math import contrast_ratio, rgb_string_to_hex

DANGEROUS_TAGS = {"script", "iframe", "object", "embed", "form", "input", "textarea", "select", "applet"}
STYLE_COLOR_RE = re.compile(r"(?<![a-zA-Z-])color\s*:\s*([^;\"']+)", re.IGNORECASE)
STYLE_BG_RE = re.compile(r"background(?:-color)?\s*:\s*([^;\"']+)", re.IGNORECASE)
GMAIL_CLIP_LIMIT_BYTES = 102 * 1024


def _parse_css_color(raw: str) -> str | None:
    if not raw:
        return None
    token = raw.strip().split()[0].strip()
    if token.startswith("#"):
        return rgb_string_to_hex(token)
    if token.lower().startswith("rgb"):
        return rgb_string_to_hex(raw.strip())
    return None


def _build_asset_lookup(ds: DesignSystem) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for asset in ds.assets:
        url = asset.url.strip()
        if url:
            lookup[url] = url
            lookup[url.rstrip("/")] = url
    return lookup


def _inline_local_upload_as_data_uri(url: str) -> str | None:
    if not url.startswith("/api/assets/"):
        return None
    filename = url.removeprefix("/api/assets/").strip("/")
    if "/" in filename or ".." in filename:
        return None
    file_path = Path(settings.uploads_dir) / filename
    if not file_path.is_file():
        return None
    data = file_path.read_bytes()
    if len(data) > 250 * 1024:
        return None
    mime, _ = mimetypes.guess_type(str(file_path))
    mime = mime or "image/png"
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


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
    verified_lookup = _build_asset_lookup(ds)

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
            el["target"] = "_blank"
            el["rel"] = "noopener noreferrer"

        # Verify every <img> against the brand's real asset catalog
        if el.name == "img":
            src = str(el.get("src", "")).strip()
            alt = str(el.get("alt", "")).strip()
            is_data = src.startswith("data:image/")
            is_verified = (src in verified_lookup) or (src.rstrip("/") in verified_lookup) or is_data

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
            if additions:
                sep = ";" if existing_style and not existing_style.endswith(";") else ""
                el["style"] = f"{existing_style}{sep}{';'.join(additions)};"

        # Deterministic inline contrast check where both fg and bg are declared on the element
        style_str = str(el.get("style", ""))
        if style_str and el.get_text(strip=True):
            fg_m = STYLE_COLOR_RE.search(style_str)
            bg_m = STYLE_BG_RE.search(style_str)
            if fg_m and bg_m:
                fg_hex = _parse_css_color(fg_m.group(1))
                bg_hex = _parse_css_color(bg_m.group(1))
                if fg_hex and bg_hex:
                    ratio = contrast_ratio(fg_hex, bg_hex)
                    min_contrast = ratio if min_contrast is None else min(min_contrast, ratio)
                    if ratio < 4.5:
                        issues.append(
                            QAIssue(
                                severity="warning",
                                code="LOW_CONTRAST",
                                block_id=block.block_id,
                                message=(
                                    f"Contrast {ratio}:1 ({fg_hex} on {bg_hex}) in '{block.block_id}' "
                                    "is below WCAG AA (4.5:1)."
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
      color: {ds.palette.primary.hex};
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
