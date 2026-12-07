import json
from types import SimpleNamespace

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


class _FakeAsyncClient:
    """In-memory Interactions API stub strictly for unit-testing streaming state transitions."""

    def __init__(self, scripted_events: list[dict]) -> None:
        self._events = scripted_events
        self.aio = SimpleNamespace(interactions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        async def _gen():
            for ev in self._events:
                yield ev

        return _gen()


@pytest.mark.asyncio
async def test_studio_create_then_surgical_patch_and_learning_loop(tmp_path) -> None:
    db = Database(str(tmp_path / "studio_test.db"))
    brand = _seed_brand(db)
    session = db.create_session(brand.brand_id, title="Black Friday")

    # Turn 1: CREATE mode streams envelope + 3 blocks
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

    fake_turn1 = _FakeAsyncClient(
        [
            {
                "event_type": "step.delta",
                "delta": {"type": "thought_summary", "content": {"type": "text", "text": "Planning 3 blocks."}},
            },
            {"event_type": "step.delta", "delta": {"type": "text", "text": turn1_text}},
            {
                "event_type": "interaction.completed",
                "interaction": {
                    "id": "int_1",
                    "status": "completed",
                    "usage": {
                        "total_input_tokens": 3000,
                        "total_cached_tokens": 0,
                        "total_output_tokens": 900,
                        "total_thought_tokens": 200,
                        "total_tokens": 4100,
                    },
                },
            },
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
    assert "turn.started" in names1
    assert "thought.delta" in names1
    assert "envelope.updated" in names1
    assert names1.count("block.committed") == 3
    assert names1[-1] == "turn.completed"

    v1 = db.get_email_version(session.session_id, version=1)
    assert v1 is not None
    assert len(v1.blocks) == 3
    assert "20% di sconto" in v1.compiled_html

    # Turn 2: PATCH mode edits ONLY hero-offer + envelope and saves a learned preference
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

    fake_turn2 = _FakeAsyncClient(
        [
            {"event_type": "step.delta", "delta": {"type": "text", "text": turn2_text}},
            {
                "event_type": "interaction.completed",
                "interaction": {
                    "id": "int_2",
                    "status": "completed",
                    "usage": {
                        "total_input_tokens": 3600,
                        "total_cached_tokens": 2800,
                        "total_output_tokens": 420,
                        "total_thought_tokens": 100,
                        "total_tokens": 4120,
                    },
                },
            },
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
    assert names2.count("block.committed") == 1
    assert "preference.learned" in names2

    v2 = db.get_email_version(session.session_id, version=2)
    assert v2 is not None
    assert [b.block_id for b in v2.blocks] == ["header-brand", "hero-offer", "footer-legal"]
    assert "30% di sconto" in v2.compiled_html
    # Header and footer remained completely untouched
    assert v2.blocks[0].html_fragment == v1.blocks[0].html_fragment
    assert v2.blocks[2].html_fragment == v1.blocks[2].html_fragment

    # Learned preference persisted on brand and automatically injected into future prompts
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

    # Simulate Gemini emitting only a thought delta then failing without interaction.completed
    broken_client = _FakeAsyncClient(
        [
            {
                "event_type": "step.delta",
                "delta": {"type": "thought_summary", "content": {"type": "text", "text": "Thinking..."}},
            },
            {"event_type": "error", "error": {"message": "429 rate limit"}},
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
    assert "agent.status" in names  # Escalation attempted
    assert "error" in names  # Surfaced real error instead of 'No email changes were needed'
    assert "turn.completed" not in names


@pytest.mark.asyncio
async def test_failover_recovers_after_503_on_first_attempt(tmp_path) -> None:
    db = Database(str(tmp_path / "failover.db"))
    brand = _seed_brand(db)
    sess = db.create_session(brand.brand_id)

    calls: list[str] = []

    class _FlakyThenHealthyClient:
        def __init__(self) -> None:
            self.aio = SimpleNamespace(interactions=SimpleNamespace(create=self._create))

        async def _create(self, **kwargs):
            calls.append(kwargs.get("model", ""))
            if len(calls) == 1:
                raise RuntimeError("503 UNAVAILABLE: experiencing high demand")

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
                    json.dumps({"op": "assistant_message", "text": "Done after fast retry."}),
                ]
            )

            async def _gen():
                yield {"event_type": "step.delta", "delta": {"type": "text", "text": payload}}
                yield {
                    "event_type": "interaction.completed",
                    "interaction": {
                        "id": "int_ok",
                        "status": "completed",
                        "usage": {"total_input_tokens": 1200, "total_output_tokens": 300, "total_tokens": 1500},
                    },
                }

            return _gen()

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
        def __init__(self) -> None:
            self.aio = SimpleNamespace(interactions=SimpleNamespace(create=self._create))

        async def _create(self, **kwargs):
            prompts_seen.append(kwargs.get("input", ""))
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

                async def _gen1():
                    yield {"event_type": "step.delta", "delta": {"type": "text", "text": part1}}
                    yield {"event_type": "error", "error": {"code": "service_unavailable", "message": "503 high demand"}}

                return _gen1()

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

            async def _gen2():
                yield {"event_type": "step.delta", "delta": {"type": "text", "text": part2}}
                yield {
                    "event_type": "interaction.completed",
                    "interaction": {
                        "id": "int_resumed",
                        "status": "completed",
                        "usage": {"total_input_tokens": 1100, "total_output_tokens": 250, "total_tokens": 1350},
                    },
                }

            return _gen2()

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
