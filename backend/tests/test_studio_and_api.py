import json

import pytest
from fastapi.testclient import TestClient

from app.db import Database
from app.main import create_app
from app.schemas.design_system import (
    ButtonStyleSpec,
    ColorToken,
    DesignSystem,
    LayoutStyleSpec,
    PaletteSpec,
    TypographySpec,
    VoiceProfile,
)
from app.services.openrouter_client import OpenRouterStreamEvent
from app.services.studio_agent import (
    _build_turn_prompt,
    build_brand_system_instruction,
    stream_studio_turn,
)


def _seed_brand(db: Database) -> DesignSystem:
    ds = DesignSystem(
        brand_id="brand_velasca_test",
        website_url="https://it.velasca.com",
        brand_name="Velasca",
        brand_summary="Handcrafted Italian leather shoes.",
        palette=PaletteSpec(
            theme_mode="light",
            background=ColorToken(hex="#FAF8F5"),
            surface=ColorToken(hex="#F2EDE4"),
            primary=ColorToken(hex="#1B2A4A"),
            secondary=ColorToken(hex="#7A5C3E"),
            accent=ColorToken(hex="#B08D57"),
            text_primary=ColorToken(hex="#1C1C1C"),
            text_muted=ColorToken(hex="#5E5A54"),
            cta_background=ColorToken(hex="#1B2A4A"),
            cta_text=ColorToken(hex="#FFFFFF"),
            border=ColorToken(hex="#E2DDD4"),
        ),
        typography=TypographySpec(heading_font="Playfair Display", body_font="Inter"),
        button_style=ButtonStyleSpec(border_radius_px=2),
        layout=LayoutStyleSpec(email_width_px=600),
        voice=VoiceProfile(
            primary_language="it",
            formality="informal_tu",
            persona_summary="Warm artisanal Italian storytelling.",
            exclamation_policy="never",
        ),
    )
    return db.save_brand(ds)


class _FakeOpenRouterClient:
    """In-memory OpenRouter stub strictly for unit-testing streaming state transitions."""

    def __init__(self, scripted_events: list[OpenRouterStreamEvent]) -> None:
        self._events = scripted_events
        self.models_called: list[str] = []

    async def stream_chat_completion(self, *, model: str, **kwargs):
        self.models_called.append(model)
        for ev in self._events:
            yield ev


@pytest.mark.asyncio
async def test_studio_create_then_surgical_patch_and_learning_loop(tmp_path) -> None:
    db = Database(str(tmp_path / "studio_test.db"))
    brand = _seed_brand(db)
    session = db.create_session(brand.brand_id, title="Black Friday")

    # Turn 1: CREATE mode routes to Claude Sonnet 5.5 and streams envelope + 3 blocks
    turn1_text = "\n".join(
        [
            json.dumps(
                {
                    "op": "set_envelope",
                    "subject_line": "Black Friday: 20% sui nostri classici",
                    "preheader_text": "Fatti a mano nelle Marche.",
                    "reasoning": "Tone matches Velasca Italian voice without hype.",
                    "design_rules_applied": ["voice.primary_language=it"],
                }
            ),
            json.dumps(
                {
                    "op": "upsert_block",
                    "block_id": "header-brand",
                    "block_type": "header",
                    "label": "Header",
                    "html_fragment": '<table role="presentation" width="100%"><tr><td align="center">VELASCA</td></tr></table>',
                    "reasoning": {"why_visual": "Centered wordmark", "why_copy": "Minimal brand mark"},
                }
            ),
            json.dumps(
                {
                    "op": "upsert_block",
                    "block_id": "hero-offer",
                    "block_type": "hero",
                    "label": "Hero Offer",
                    "html_fragment": '<table role="presentation" width="100%"><tr><td>20% di sconto per il Black Friday</td></tr></table>',
                    "reasoning": {"why_visual": "Cream surface", "why_copy": "States 20% offer calmly"},
                }
            ),
            json.dumps(
                {
                    "op": "upsert_block",
                    "block_id": "footer-legal",
                    "block_type": "footer",
                    "label": "Footer",
                    "html_fragment": '<table role="presentation" width="100%"><tr><td>Velasca Milano — Disiscriviti</td></tr></table>',
                    "reasoning": {"why_visual": "Muted footer", "why_copy": "Italian unsubscribe link"},
                }
            ),
            json.dumps({"op": "assistant_message", "text": "Ho creato la bozza Black Friday al 20%."}),
        ]
    )

    fake_turn1 = _FakeOpenRouterClient(
        [
            OpenRouterStreamEvent(kind="reasoning", text="Planning 3 Italian blocks."),
            OpenRouterStreamEvent(kind="text", text=turn1_text),
            OpenRouterStreamEvent(
                kind="usage",
                model="anthropic/claude-sonnet-5.5",
                response_id="gen_1",
                usage={
                    "prompt_tokens": 3000,
                    "completion_tokens": 1100,
                    "total_tokens": 4100,
                    "prompt_tokens_details": {"cached_tokens": 0},
                    "completion_tokens_details": {"reasoning_tokens": 200},
                    "cost": 0.017,
                },
            ),
            OpenRouterStreamEvent(kind="done", response_id="gen_1"),
        ]
    )

    events1 = [
        ev
        async for ev in stream_studio_turn(
            db=db,
            session_id=session.session_id,
            user_message="Genera una email Black Friday con 20% di sconto",
            client=fake_turn1,  # type: ignore[arg-type]
        )
    ]
    names1 = [e[0] for e in events1]
    assert fake_turn1.models_called == ["anthropic/claude-sonnet-5.5"]
    assert "turn.started" in names1
    assert "thought.delta" in names1
    assert "envelope.updated" in names1
    assert names1.count("block.committed") == 3
    assert names1[-1] == "turn.completed"

    v1 = db.get_email_version(session.session_id, version=1)
    assert v1 is not None
    assert len(v1.blocks) == 3
    assert "20% di sconto" in v1.compiled_html

    # Turn 2: PATCH mode routes to Claude Haiku 5.5, edits ONLY hero-offer + envelope, saves learned preference
    turn2_text = "\n".join(
        [
            json.dumps(
                {
                    "op": "set_envelope",
                    "subject_line": "Ultime ore: 30% sui nostri classici",
                    "preheader_text": "L'offerta termina a mezzanotte.",
                    "reasoning": "Raised discount to 30% with refined urgency.",
                }
            ),
            json.dumps(
                {
                    "op": "upsert_block",
                    "block_id": "hero-offer",
                    "block_type": "hero",
                    "label": "Hero Offer",
                    "html_fragment": '<table role="presentation" width="100%"><tr><td>Ultime ore: 30% di sconto fino a mezzanotte</td></tr></table>',
                    "reasoning": {"why_visual": "Kept palette", "why_copy": "Updated to 30% + deadline"},
                }
            ),
            json.dumps(
                {
                    "op": "learn_preference",
                    "category": "subject",
                    "rule": "Never include emojis in subject lines.",
                }
            ),
            json.dumps({"op": "assistant_message", "text": "Aggiornato al 30% con urgenza su oggetto e hero."}),
        ]
    )

    fake_turn2 = _FakeOpenRouterClient(
        [
            OpenRouterStreamEvent(kind="text", text=turn2_text),
            OpenRouterStreamEvent(
                kind="usage",
                model="anthropic/claude-haiku-5.5",
                response_id="gen_2",
                usage={
                    "prompt_tokens": 3600,
                    "completion_tokens": 520,
                    "total_tokens": 4120,
                    "prompt_tokens_details": {"cached_tokens": 2800},
                    "completion_tokens_details": {"reasoning_tokens": 100},
                    "cost": 0.0004,
                },
            ),
            OpenRouterStreamEvent(kind="done", response_id="gen_2"),
        ]
    )

    events2 = [
        ev
        async for ev in stream_studio_turn(
            db=db,
            session_id=session.session_id,
            user_message="Portalo al 30%, aggiungi urgenza e non usare mai emoji negli oggetti",
            client=fake_turn2,  # type: ignore[arg-type]
        )
    ]
    names2 = [e[0] for e in events2]
    assert fake_turn2.models_called == ["anthropic/claude-haiku-5.5"]
    assert names2.count("block.committed") == 1
    assert "preference.learned" in names2

    v2 = db.get_email_version(session.session_id, version=2)
    assert v2 is not None
    assert [b.block_id for b in v2.blocks] == ["header-brand", "hero-offer", "footer-legal"]
    assert "30% di sconto" in v2.compiled_html
    assert v2.blocks[0].html_fragment == v1.blocks[0].html_fragment
    assert v2.blocks[2].html_fragment == v1.blocks[2].html_fragment

    refreshed_brand = db.get_brand(brand.brand_id)
    assert refreshed_brand is not None
    assert len(refreshed_brand.learned_preferences) == 1
    assert "Never include emojis in subject lines." in build_brand_system_instruction(refreshed_brand)


def test_fastapi_routes_and_export(tmp_path) -> None:
    app = create_app(db_path=str(tmp_path / "api_test.db"))
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert "openrouter_key_configured" in health.json()

        brand = _seed_brand(app.state.db)
        listed = client.get("/api/brands")
        assert listed.status_code == 200
        assert listed.json()[0]["brand_id"] == brand.brand_id

        patched = client.patch(
            f"/api/brands/{brand.brand_id}",
            json={
                "tagline": "Artigianalità italiana dal 2013",
                "palette": brand.palette.model_dump(),
                "typography": {
                    **brand.typography.model_dump(),
                    "heading_font": "Georgia",
                    "email_safe_heading_stack": "Georgia, serif",
                },
            },
        )
        assert patched.status_code == 200
        assert patched.json()["tagline"] == "Artigianalità italiana dal 2013"
        assert patched.json()["typography"]["heading_font"] == "Georgia"

        sess_resp = client.post("/api/sessions", json={"brand_id": brand.brand_id})
        assert sess_resp.status_code == 200
        sess_id = sess_resp.json()["session_id"]

        state = client.get(f"/api/sessions/{sess_id}")
        assert state.status_code == 200
        assert state.json()["current_document"] is None

        # Verify SPA catch-all never allows URL-encoded path traversal outside dist/
        trav = client.get("/..%2f..%2fpyproject.toml")
        assert "[project]" not in trav.text

        # Verify standalone HTML export handles non-Latin-1 punctuation in brand_name without HTTP 500
        from app.schemas.email_document import EmailBlock, EmailEnvelope
        from app.services.email_compiler import compile_email_document

        unicode_brand = brand.model_copy(update={"brand_name": "Maison L\u2019Or\u00e9al \u2014 Paris"})
        app.state.db.save_brand(unicode_brand)
        doc = compile_email_document(
            EmailEnvelope(subject_line="Bonjour"),
            [
                EmailBlock(
                    block_id="hero-1",
                    block_type="hero",
                    label="Hero",
                    html_fragment="<table><tr><td>Bonjour Paris</td></tr></table>",
                )
            ],
            unicode_brand,
        )
        app.state.db.save_email_version(sess_id, doc)
        exp = client.get(f"/api/sessions/{sess_id}/export")
        assert exp.status_code == 200
        assert 'filename="maison-loreal-paris-v1.html"' in exp.headers.get("content-disposition", "")


def test_target_block_id_injects_strict_scope_lock(tmp_path) -> None:
    db = Database(str(tmp_path / "target_lock.db"))
    brand = _seed_brand(db)
    sess = db.create_session(brand.brand_id)
    from app.schemas.email_document import EmailBlock, EmailEnvelope
    from app.services.email_compiler import compile_email_document

    doc = compile_email_document(
        EmailEnvelope(subject_line="Original"),
        [
            EmailBlock(
                block_id="hero-main",
                block_type="hero",
                label="Hero",
                html_fragment="<table><tr><td>Hero</td></tr></table>",
            )
        ],
        brand,
    )
    db.save_email_version(sess.session_id, doc)

    block_prompt = _build_turn_prompt(
        "Shorten headline", "patch", doc, [], target_block_id="hero-main"
    )
    assert "TARGET LOCK" in block_prompt
    assert "`hero-main`" in block_prompt

    env_prompt = _build_turn_prompt(
        "Make subject punchier", "patch", doc, [], target_block_id="__envelope__"
    )
    assert "Subject Line & Preheader" in env_prompt

    multi_prompt = _build_turn_prompt(
        "Tighten both", "patch", doc, [], target_block_ids=["header-brand", "hero-main"]
    )
    assert "`header-brand`" in multi_prompt
    assert "`hero-main`" in multi_prompt


@pytest.mark.asyncio
async def test_interrupted_zero_token_stream_triggers_escalation_and_error(tmp_path) -> None:
    db = Database(str(tmp_path / "dropped_stream.db"))
    brand = _seed_brand(db)
    sess = db.create_session(brand.brand_id)

    broken_client = _FakeOpenRouterClient(
        [
            OpenRouterStreamEvent(kind="reasoning", text="Thinking..."),
            OpenRouterStreamEvent(kind="error", error="HTTP 429: rate limit exceeded"),
        ]
    )

    events = [
        ev
        async for ev in stream_studio_turn(
            db=db,
            session_id=sess.session_id,
            user_message="Create a newsletter",
            client=broken_client,  # type: ignore[arg-type]
        )
    ]
    names = [e[0] for e in events]
    assert len(broken_client.models_called) >= 2
    assert "agent.status" in names
    assert "error" in names
    assert "turn.completed" not in names


@pytest.mark.asyncio
async def test_failover_recovers_after_503_on_first_attempt(tmp_path) -> None:
    db = Database(str(tmp_path / "failover.db"))
    brand = _seed_brand(db)
    sess = db.create_session(brand.brand_id)

    calls: list[str] = []

    class _FlakyThenHealthyClient:
        async def stream_chat_completion(self, *, model: str, **kwargs):
            calls.append(model)
            if len(calls) == 1:
                raise RuntimeError("HTTP 503: upstream provider overloaded")

            payload = "\n".join(
                [
                    json.dumps({"op": "set_envelope", "subject_line": "Recovered Subject", "preheader_text": "Fast failover"}),
                    json.dumps(
                        {
                            "op": "upsert_block",
                            "block_id": "header-recovered",
                            "block_type": "header",
                            "label": "Header",
                            "html_fragment": "<table><tr><td>Header</td></tr></table>",
                        }
                    ),
                    json.dumps(
                        {
                            "op": "upsert_block",
                            "block_id": "hero-recovered",
                            "block_type": "hero",
                            "label": "Hero",
                            "html_fragment": "<table><tr><td>Recovered email</td></tr></table>",
                        }
                    ),
                    json.dumps({"op": "assistant_message", "text": "Done after cross-provider failover."}),
                ]
            )
            yield OpenRouterStreamEvent(kind="text", text=payload)
            yield OpenRouterStreamEvent(
                kind="usage",
                model=model,
                usage={"prompt_tokens": 1200, "completion_tokens": 300, "total_tokens": 1500, "cost": 0.0027},
            )
            yield OpenRouterStreamEvent(kind="done")

    events = [
        ev
        async for ev in stream_studio_turn(
            db=db,
            session_id=sess.session_id,
            user_message="Generate a quick campaign",
            client=_FlakyThenHealthyClient(),  # type: ignore[arg-type]
        )
    ]
    names = [e[0] for e in events]
    assert len(calls) == 2
    assert calls[0].startswith("anthropic/")
    assert calls[1].startswith("openai/")  # Cross-provider failover!
    assert "agent.status" in names
    assert "block.committed" in names
    assert names[-1] == "turn.completed"


@pytest.mark.asyncio
async def test_mid_stream_drop_resumes_remaining_blocks_without_duplicates(tmp_path) -> None:
    db = Database(str(tmp_path / "resume.db"))
    brand = _seed_brand(db)
    sess = db.create_session(brand.brand_id)

    prompts_seen: list[str] = []

    class _MidStreamDropClient:
        async def stream_chat_completion(self, *, messages: list[dict], model: str, **kwargs):
            user_prompt = str(messages[-1]["content"])
            prompts_seen.append(user_prompt)
            if len(prompts_seen) == 1:
                part1 = "\n".join(
                    [
                        json.dumps({"op": "set_envelope", "subject_line": "Mid Resume", "preheader_text": "Part 1"}),
                        json.dumps(
                            {
                                "op": "upsert_block",
                                "block_id": "header-1",
                                "block_type": "header",
                                "label": "Header",
                                "html_fragment": "<table><tr><td>Header</td></tr></table>",
                            }
                        ),
                    ]
                )
                yield OpenRouterStreamEvent(kind="text", text=part1)
                yield OpenRouterStreamEvent(kind="error", error="HTTP 503: provider drop")
                return

            part2 = "\n".join(
                [
                    json.dumps(
                        {
                            "op": "upsert_block",
                            "block_id": "hero-2",
                            "block_type": "hero",
                            "label": "Hero",
                            "html_fragment": "<table><tr><td>Hero resumed</td></tr></table>",
                        }
                    ),
                    json.dumps({"op": "assistant_message", "text": "Completed after mid-stream resume."}),
                ]
            )
            yield OpenRouterStreamEvent(kind="text", text=part2)
            yield OpenRouterStreamEvent(
                kind="usage",
                model=model,
                usage={"prompt_tokens": 1100, "completion_tokens": 250, "total_tokens": 1350, "cost": 0.0021},
            )
            yield OpenRouterStreamEvent(kind="done")

    events = [
        ev
        async for ev in stream_studio_turn(
            db=db,
            session_id=sess.session_id,
            user_message="Create an email",
            client=_MidStreamDropClient(),  # type: ignore[arg-type]
        )
    ]
    assert len(prompts_seen) == 2
    assert "MID-STREAM RESUME" in prompts_seen[1]
    assert "header-1" in prompts_seen[1]
    assert events[-1][0] == "turn.completed"
    saved = db.get_email_version(sess.session_id, 1)
    assert saved is not None
    assert [b.block_id for b in saved.blocks] == ["header-1", "hero-2", "footer-brand"]


async def test_historical_base_version_patch_branches_into_v3_without_overwriting_v2(tmp_path) -> None:
    db = Database(str(tmp_path / "branch.db"))
    brand = _seed_brand(db)
    sess = db.create_session(brand.brand_id)
    from app.schemas.email_document import EmailBlock, EmailEnvelope
    from app.services.email_compiler import compile_email_document

    v1 = compile_email_document(
        EmailEnvelope(subject_line="V1 Subject"),
        [
            EmailBlock(
                block_id="hero-1",
                block_type="hero",
                label="Hero",
                html_fragment="<table><tr><td>V1 Hero</td></tr></table>",
            ),
            EmailBlock(
                block_id="offer-1",
                block_type="offer_banner",
                label="Offer",
                html_fragment="<table><tr><td>V1 Offer 20%</td></tr></table>",
            ),
        ],
        brand,
        version=1,
    )
    db.save_email_version(sess.session_id, v1)

    v2 = compile_email_document(
        EmailEnvelope(subject_line="V2 Subject"),
        [
            EmailBlock(
                block_id="hero-1",
                block_type="hero",
                label="Hero",
                html_fragment="<table><tr><td>V2 Hero</td></tr></table>",
            ),
            EmailBlock(
                block_id="offer-1",
                block_type="offer_banner",
                label="Offer",
                html_fragment="<table><tr><td>V2 Offer 50%</td></tr></table>",
            ),
        ],
        brand,
        version=2,
    )
    db.save_email_version(sess.session_id, v2)

    class _PatchFromV1Client:
        async def stream_chat_completion(self, *, model: str, messages, **kwargs):
            ndjson = "\n".join(
                [
                    json.dumps(
                        {
                            "op": "upsert_block",
                            "block_id": "hero-1",
                            "block_type": "hero",
                            "label": "Hero",
                            "html_fragment": "<table><tr><td>V3 Hero branched from V1</td></tr></table>",
                        }
                    ),
                    json.dumps({"op": "assistant_message", "text": "Patched from v1 into v3."}),
                ]
            )
            yield OpenRouterStreamEvent(kind="text", text=ndjson)
            yield OpenRouterStreamEvent(
                kind="usage",
                model=model,
                usage={"prompt_tokens": 500, "completion_tokens": 120, "total_tokens": 620, "cost": 0.0002},
            )
            yield OpenRouterStreamEvent(kind="done")

    _ = [
        ev
        async for ev in stream_studio_turn(
            db=db,
            session_id=sess.session_id,
            user_message="Update hero from v1",
            base_version=1,
            client=_PatchFromV1Client(),  # type: ignore[arg-type]
        )
    ]

    assert db.list_email_versions(sess.session_id) == [1, 2, 3]
    kept_v2 = db.get_email_version(sess.session_id, 2)
    branched_v3 = db.get_email_version(sess.session_id, 3)
    assert kept_v2 is not None and "V2 Offer 50%" in kept_v2.compiled_html
    assert branched_v3 is not None
    # Offer block in v3 came from v1 (20%), not v2 (50%), while hero has the new v3 edit
    assert "V1 Offer 20%" in branched_v3.compiled_html
    assert "V3 Hero branched from V1" in branched_v3.compiled_html


async def test_patch_failover_on_malformed_json_does_not_skip_or_block_existing_sections(tmp_path) -> None:
    db = Database(str(tmp_path / "patch_failover.db"))
    brand = _seed_brand(db)
    sess = db.create_session(brand.brand_id)
    from app.schemas.email_document import EmailBlock, EmailEnvelope
    from app.services.email_compiler import compile_email_document

    v1 = compile_email_document(
        EmailEnvelope(subject_line="Original"),
        [
            EmailBlock(block_id="header-1", block_type="header", label="Header", html_fragment="<table><tr><td>Header</td></tr></table>"),
            EmailBlock(block_id="hero-1", block_type="hero", label="Hero", html_fragment="<table><tr><td>Hero 20%</td></tr></table>"),
            EmailBlock(block_id="footer-1", block_type="footer", label="Footer", html_fragment="<table><tr><td>Footer</td></tr></table>"),
        ],
        brand,
        version=1,
    )
    db.save_email_version(sess.session_id, v1)

    prompts_seen: list[str] = []

    class _PatchFailoverClient:
        async def stream_chat_completion(self, *, model: str, messages, **kwargs):
            prompts_seen.append(str(messages[-1]["content"]))
            if len(prompts_seen) == 1:
                # Attempt 1 emits malformed JSON and closes without [DONE] (no stream_errors)
                yield OpenRouterStreamEvent(kind="text", text="{not valid json")
                return
            ndjson = "\n".join(
                [
                    json.dumps(
                        {
                            "op": "upsert_block",
                            "block_id": "hero-1",
                            "block_type": "hero",
                            "label": "Hero",
                            "html_fragment": "<table><tr><td>Hero 35%</td></tr></table>",
                        }
                    ),
                    json.dumps({"op": "assistant_message", "text": "Updated hero to 35% on fallback."}),
                ]
            )
            yield OpenRouterStreamEvent(kind="text", text=ndjson)
            yield OpenRouterStreamEvent(
                kind="usage",
                model=model,
                usage={"prompt_tokens": 400, "completion_tokens": 110, "total_tokens": 510, "cost": 0.0003},
            )
            yield OpenRouterStreamEvent(kind="done")

    events = [
        ev
        async for ev in stream_studio_turn(
            db=db,
            session_id=sess.session_id,
            user_message="Update hero to 35%",
            client=_PatchFailoverClient(),  # type: ignore[arg-type]
        )
    ]
    assert len(prompts_seen) == 2
    assert "MID-STREAM RESUME" not in prompts_seen[1]
    assert events[-1][0] == "turn.completed"
    v2 = db.get_email_version(sess.session_id, 2)
    assert v2 is not None and "Hero 35%" in v2.compiled_html
