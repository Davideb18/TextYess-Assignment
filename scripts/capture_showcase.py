"""End-to-end live showcase and cost benchmark runner.

Runs real OpenRouter multi-provider extractions, streaming email generations, surgical
follow-up edits, and Playwright 600px/375px render checks on two contrasting public brands
(Velasca + conflict PDF and Nothing), capturing real UI screenshots into docs/assets/.

Usage:
    OPENROUTER_API_KEY=your_key uv run --directory backend python ../scripts/capture_showcase.py
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
ASSETS_DIR = ROOT_DIR / "docs" / "assets"
FIXTURES_DIR = ROOT_DIR / "fixtures"

sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

from app.db import Database  # noqa: E402
from app.services.brand_analyzer import synthesize_design_system  # noqa: E402
from app.services.documents import parse_uploaded_file  # noqa: E402
from app.services.harvester import harvest_website  # noqa: E402
from app.services.studio_agent import stream_studio_turn  # noqa: E402
from app.services.visual_verifier import verify_email_render  # noqa: E402

load_dotenv(ROOT_DIR / ".env")


async def run_brand_case(
    db: Database,
    *,
    slug: str,
    url: str,
    pdf_path: Path | None,
    initial_prompt: str,
    followup_prompt: str,
) -> dict:
    print(f"\n==> [{slug}] Harvesting {url}...")
    t0 = time.perf_counter()
    harvest = await harvest_website(url)
    docs = []
    if pdf_path and pdf_path.is_file():
        docs.append(parse_uploaded_file(pdf_path.name, "application/pdf", pdf_path.read_bytes()))

    print(f"==> [{slug}] Synthesizing Design System via OpenRouter...")
    ds, ds_usage = await synthesize_design_system(harvest, docs)
    db.save_brand(ds)
    setup_ms = int((time.perf_counter() - t0) * 1000)

    session = db.create_session(ds.brand_id, title=f"{ds.brand_name} — Showcase")

    print(f"==> [{slug}] Streaming Turn 1 (create)...")
    t1_trace = None
    async for ev_name, payload in stream_studio_turn(
        db=db, session_id=session.session_id, user_message=initial_prompt
    ):
        if ev_name == "turn.completed":
            t1_trace = payload["trace"]

    print(f"==> [{slug}] Streaming Turn 2 (surgical patch)...")
    t2_trace = None
    async for ev_name, payload in stream_studio_turn(
        db=db, session_id=session.session_id, user_message=followup_prompt
    ):
        if ev_name == "turn.completed":
            t2_trace = payload["trace"]

    v2 = db.get_email_version(session.session_id, version=2) or db.get_email_version(session.session_id)
    render_res = None
    if v2:
        print(f"==> [{slug}] Verifying 600px/375px Chromium render + visual QA...")
        render_res = await verify_email_render(v2, ds, include_visual_audit=True)

    return {
        "slug": slug,
        "brand_id": ds.brand_id,
        "brand_name": ds.brand_name,
        "session_id": session.session_id,
        "language": ds.voice.primary_language,
        "theme_mode": ds.palette.theme_mode,
        "conflicts_detected": len(ds.conflicts),
        "setup_latency_ms": setup_ms,
        "setup_usage": ds_usage.model_dump(),
        "turn1_trace": t1_trace,
        "turn2_trace": t2_trace,
        "render_check": {
            "desktop_overflow_px": render_res.desktop_overflow_px,
            "mobile_overflow_px": render_res.mobile_overflow_px,
            "broken_images": render_res.broken_image_count,
            "visual_score_1_to_5": render_res.visual_audit.visual_score_1_to_5
            if render_res.visual_audit
            else None,
            "on_brand": render_res.visual_audit.on_brand if render_res.visual_audit else None,
            "audit_cost_usd": render_res.audit_usage.estimated_cost_usd
            if render_res.audit_usage
            else 0.0,
            "audit_model": render_res.audit_usage.model if render_res.audit_usage else None,
        }
        if render_res
        else None,
    }


async def capture_ui_screenshots(db_path: Path, cases: list[dict]) -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DATABASE_PATH": str(db_path)}
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8021"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        for _ in range(40):
            try:
                with urllib.request.urlopen("http://127.0.0.1:8021/api/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.25)

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1440, "height": 960})
            await page.goto("http://127.0.0.1:8021/", wait_until="networkidle")

            for case in cases:
                slug = case["slug"]
                name = case["brand_name"]
                await page.locator("aside").get_by_text(name, exact=False).first.click()
                await page.wait_for_timeout(500)
                await page.screenshot(path=str(ASSETS_DIR / f"{slug}_setup.png"), full_page=False)

                await page.get_by_role("button", name="Open in Email Studio").click()
                await page.wait_for_timeout(900)
                # Open reasoning on the second section pill if available
                pills = page.locator("button").filter(has_text="Hero")
                if await pills.count() > 0:
                    await pills.first.click()
                    await page.wait_for_timeout(300)
                await page.screenshot(path=str(ASSETS_DIR / f"{slug}_studio.png"), full_page=False)

                await page.get_by_role("button", name="1. Setup & Design System").click()
                await page.wait_for_timeout(400)

            await browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


async def main() -> None:
    if not os.environ.get("OPENROUTER_API_KEY"):
        print("Error: OPENROUTER_API_KEY must be set in .env or environment before running capture_showcase.py.")
        sys.exit(1)

    import tempfile

    with tempfile.TemporaryDirectory(prefix="textyess_showcase_") as tmpdir:
        db_path = Path(tmpdir) / "showcase.db"
        db = Database(str(db_path))

        cases = [
            await run_brand_case(
                db,
                slug="velasca",
                url="https://it.velasca.com",
                pdf_path=FIXTURES_DIR / "sample_brand_guideline_conflict.pdf",
                initial_prompt="Genera un'email per il Black Friday con il 20% di sconto sulle nostre scarpe artigianali.",
                followup_prompt="Portalo al 30%, aggiungi urgenza elegante per le ultime 24 ore e non usare mai emoji negli oggetti.",
            ),
            await run_brand_case(
                db,
                slug="nothing",
                url="https://nothing.tech",
                pdf_path=None,
                initial_prompt="Generate a product launch email introducing a limited Black Friday 20% offer on our latest audio gear.",
                followup_prompt="Make it 30% off for the final 12 hours and tighten the hero CTA to two words.",
            ),
        ]

        await capture_ui_screenshots(db_path, cases)

    metrics_path = ASSETS_DIR / "benchmark_metrics.json"
    metrics_path.write_text(json.dumps(cases, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved live screenshots and metrics to {ASSETS_DIR}")


if __name__ == "__main__":
    asyncio.run(main())
