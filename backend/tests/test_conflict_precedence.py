import json

import pytest

from app.schemas.design_system import (
    ButtonStyleSpec,
    ColorToken,
    DesignSystemDraft,
    LayoutStyleSpec,
    PaletteSpec,
    SourceConflict,
    TypographySpec,
    VoiceProfile,
)
from app.services.brand_analyzer import (
    build_compact_json_schema,
    detect_language_drift,
    detect_storefront_language_mismatch,
    enforce_conflict_precedence,
    extract_json_object,
)
from app.services.color_math import contrast_ratio, pick_readable_text_color
from app.services.cost_tracker import usage_from_openrouter
from app.services.documents import ParsedDocument, parse_uploaded_file
from app.services.harvester import WebsiteHarvestResult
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


def _minimal_draft(
    lang: str,
    summary: str,
    persona: str,
    prompts: list[str],
    forbidden: list[str],
) -> DesignSystemDraft:
    c = ColorToken(hex="#111111")
    return DesignSystemDraft(
        brand_name="Sample",
        brand_summary=summary,
        palette=PaletteSpec(
            background=ColorToken(hex="#FFFFFF"),
            surface=ColorToken(hex="#F5F5F5"),
            primary=c,
            secondary=c,
            accent=c,
            text_primary=c,
            text_muted=c,
            cta_background=c,
            cta_text=ColorToken(hex="#FFFFFF"),
            border=ColorToken(hex="#DDDDDD"),
        ),
        typography=TypographySpec(heading_font="Georgia", body_font="Arial"),
        button_style=ButtonStyleSpec(),
        layout=LayoutStyleSpec(visual_style_summary=persona),
        voice=VoiceProfile(
            primary_language=lang,
            persona_summary=persona,
            forbidden_patterns=forbidden,
        ),
        suggested_prompts=prompts,
    )


def test_detect_language_drift_catches_mid_json_switch_and_allows_clean_profiles() -> None:
    drifted = _minimal_draft(
        lang="en",
        summary="Ethically crafted basics made from Egyptian cotton for everyday comfort.",
        persona="Sostenible, transparente, sofisticado pero accesible para todos nuestros clientes.",
        prompts=["Crea un correo para anunciar los esenciales de nuestra colección."],
        forbidden=["¡¡¡COMPRA YA!!!", "Oferta sin límites"],
    )
    drift = detect_language_drift(drifted)
    assert drift is not None and "'es'" in drift

    clean_en = _minimal_draft(
        lang="en",
        summary="Ethically crafted basics made from Egyptian cotton for everyday comfort.",
        persona="Warm, understated, and transparent with a focus on lasting quality without hype.",
        prompts=["Launch our autumn essentials collection for returning members."],
        forbidden=["BUY NOW!!!", "Limited time flash sale"],
    )
    assert detect_language_drift(clean_en) is None

    clean_it = _minimal_draft(
        lang="it",
        summary="Calzature artigianali italiane fatte a mano senza intermediari.",
        persona="Tono caldo e sobrio che valorizza la qualità della tradizione italiana senza urgenza.",
        prompts=["Presenta la nostra nuova collezione autunnale per i clienti abituali."],
        forbidden=["SCONTO PAZZO!!!", "Non perdere mai questa occasione"],
    )
    assert detect_language_drift(clean_it) is None


def test_detect_storefront_language_mismatch_guards_wrong_lang_without_false_positives() -> None:
    en_harvest = WebsiteHarvestResult(
        url="https://kotn.com",
        final_url="https://kotn.com/",
        scrape_method="playwright",
        telemetry={
            "lang": "en",
            "title": "Kotn: Premium quality basics crafted from Egyptian cotton for everyday comfort.",
            "meta_description": "Discover our collection made with authentic fabrics and transparent sourcing.",
            "headings": [{"text": "Shop our autumn essentials for the season"}],
            "paragraphs": [],
        },
    )
    wrong_it_draft = _minimal_draft(
        lang="it",
        summary="Capi essenziali in cotone egiziano.",
        persona="Tono sobrio e trasparente.",
        prompts=["Scopri la nostra collezione."],
        forbidden=["COMPRA ORA!!!"],
    )
    mismatch = detect_storefront_language_mismatch(wrong_it_draft, en_harvest, [])
    assert mismatch is not None and "'en'" in mismatch

    # Uploaded brand PDF may legitimately override website language (no false positive)
    pdf_doc = ParsedDocument(
        filename="brand.pdf",
        doc_type="brand_guideline_pdf",
        mime_type="application/pdf",
        size_bytes=100,
    )
    assert detect_storefront_language_mismatch(wrong_it_draft, en_harvest, [pdf_doc]) is None

    # Misconfigured <html lang="en"> on an actually Italian storefront must NOT trigger false positive
    misconfigured_it_harvest = WebsiteHarvestResult(
        url="https://bottega.example",
        final_url="https://bottega.example/",
        scrape_method="playwright",
        telemetry={
            "lang": "en",
            "title": "Scarpe artigianali della tradizione italiana senza intermediari",
            "meta_description": "Scopri le nostre calzature fatte a mano nella nostra bottega con cura.",
            "headings": [{"text": "I nostri modelli della nuova stagione per chi cerca qualità"}],
            "paragraphs": [],
        },
    )
    assert detect_storefront_language_mismatch(wrong_it_draft, misconfigured_it_harvest, []) is None
