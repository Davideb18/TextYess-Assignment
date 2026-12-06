import json

import pytest

from app.schemas.design_system import DesignSystemDraft, SourceConflict
from app.services.brand_analyzer import build_gemini_json_schema, enforce_conflict_precedence
from app.services.color_math import contrast_ratio, pick_readable_text_color
from app.services.cost_tracker import usage_from_sdk
from app.services.documents import parse_uploaded_file


def test_source_conflict_precedence_reorders_reversed_pdf_vs_website() -> None:
    reversed_conflict = SourceConflict(
        conflict_id="c1",
        field_path="palette.primary",
        winning_source="live_website",
        winning_value="#FF0000",
        overridden_source="brand_guideline_pdf",
        overridden_value="#1B365D",
        explanation="Website banner showed red sale.",
    )
    fixed = enforce_conflict_precedence([reversed_conflict])
    assert fixed[0].winning_source == "brand_guideline_pdf"
    assert fixed[0].winning_value == "#1B365D"
    assert fixed[0].overridden_source == "live_website"


def test_gemini_json_schema_has_no_defs_refs_or_openapi_nullable() -> None:
    schema = build_gemini_json_schema(DesignSystemDraft)
    dumped = json.dumps(schema)
    assert "$defs" not in dumped
    assert "$ref" not in dumped
    assert '"nullable"' not in dumped
    assert "palette" in schema["properties"]


def test_past_html_email_parser_extracts_styles_and_ctas() -> None:
    sample_html = b"""
    <html><body>
      <table width="600" style="background-color:#FAF8F5;font-family:Georgia, serif;">
        <tr><td>
          <h1>Welcome to Velasca</h1>
          <a href="https://velasca.com" style="background-color:#1B2A4A;color:#FFFFFF;padding:12px 24px;border-radius:4px;">Scopri la collezione</a>
        </td></tr>
      </table>
      <script>bad()</script>
    </body></html>
    """
    parsed = parse_uploaded_file("past_campaign.html", "text/html", sample_html)
    assert parsed.doc_type == "past_email_html"
    assert parsed.extracted_styles["email_width_px"] == 600
    assert "#1B2A4A" in parsed.extracted_styles["top_colors"]
    assert parsed.extracted_styles["common_button_radius_px"] == 4
    assert parsed.extracted_styles["cta_examples"][0]["label"] == "Scopri la collezione"
    assert "bad()" not in parsed.extracted_text


def test_unsupported_document_rejected() -> None:
    with pytest.raises(ValueError):
        parse_uploaded_file("archive.zip", "application/zip", b"PK\x03\x04")


def test_wcag_contrast_and_cost_tracker_cached_discount() -> None:
    assert contrast_ratio("#FFFFFF", "#000000") == 21.0
    assert pick_readable_text_color("#0B0B0B") == "#FFFFFF"
    assert pick_readable_text_color("#FAF8F5") == "#111111"

    usage = usage_from_sdk(
        {
            "total_input_tokens": 10_000,
            "total_cached_tokens": 6_000,
            "total_output_tokens": 1_000,
            "total_thought_tokens": 500,
            "total_tokens": 11_500,
        },
        "gemini-4-hydrogen",
    )
    # 4k uncached in ($0.006) + 6k cached in ($0.00045) + 1.5k out+thought ($0.01125) = $0.0177
    assert abs(usage.estimated_cost_usd - 0.0177) < 1e-6
