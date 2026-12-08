import json

import pytest

from app.schemas.design_system import DesignSystemDraft, SourceConflict
from app.services.brand_analyzer import (
    build_compact_json_schema,
    enforce_conflict_precedence,
    extract_json_object,
)
from app.services.color_math import contrast_ratio, pick_readable_text_color
from app.services.cost_tracker import usage_from_openrouter
from app.services.documents import parse_uploaded_file
from app.services.openrouter_client import _apply_prompt_cache_control, build_task_cascade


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


def test_compact_json_schema_has_no_defs_refs_or_openapi_nullable() -> None:
    schema = build_compact_json_schema(DesignSystemDraft)
    dumped = json.dumps(schema)
    assert "$defs" not in dumped
    assert "$ref" not in dumped
    assert '"nullable"' not in dumped
    assert "palette" in schema["properties"]


def test_extract_json_object_handles_fences_and_preamble() -> None:
    assert extract_json_object('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert extract_json_object('Here is the JSON:\n{"a": {"b": "}"}}\nDone.') == '{"a": {"b": "}"}}'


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


def test_wcag_contrast_and_openrouter_cost_telemetry() -> None:
    assert contrast_ratio("#FFFFFF", "#000000") == 21.0
    assert pick_readable_text_color("#0B0B0B") == "#FFFFFF"
    assert pick_readable_text_color("#FAF8F5") == "#111111"

    # 1. Exact billed OpenRouter cost takes precedence
    exact = usage_from_openrouter(
        {
            "prompt_tokens": 5_000,
            "completion_tokens": 1_200,
            "total_tokens": 6_200,
            "prompt_tokens_details": {"cached_tokens": 3_000},
            "completion_tokens_details": {"reasoning_tokens": 200},
            "cost": 0.0163,
        },
        "anthropic/claude-sonnet-5.5",
    )
    assert exact.cached_tokens == 3_000
    assert exact.thought_tokens == 200
    assert abs(exact.estimated_cost_usd - 0.0163) < 1e-6

    # 2. Fallback table calculation when `cost` is absent
    fallback = usage_from_openrouter(
        {
            "prompt_tokens": 10_000,
            "completion_tokens": 2_000,
            "total_tokens": 12_000,
            "prompt_tokens_details": {"cached_tokens": 6_000},
            "completion_tokens_details": {"reasoning_tokens": 400},
        },
        "anthropic/claude-sonnet-5.5",
    )
    # 4k uncached in ($0.008) + 6k cached in ($0.0006) + 2k completion ($0.020) = $0.0286
    assert abs(fallback.estimated_cost_usd - 0.0286) < 1e-6


def test_openrouter_cache_control_and_cross_provider_cascades() -> None:
    msgs = [{"role": "system", "content": "Brand DS"}, {"role": "user", "content": "Hi"}]
    anth = _apply_prompt_cache_control(msgs, "anthropic/claude-sonnet-5.5")
    assert isinstance(anth[0]["content"], list)
    assert anth[0]["content"][0]["cache_control"] == {"type": "ephemeral"}

    goog = _apply_prompt_cache_control(msgs, "google/gemini-3.5-flash-lite")
    assert goog[0]["content"] == "Brand DS"

    setup_models = [m for m, _ in build_task_cascade("setup", "google/gemini-3.5-flash-lite")]
    providers = {m.split("/")[0] for m in setup_models}
    assert {"google", "anthropic", "openai"}.issubset(providers)
