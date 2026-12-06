"""Brand Setup & Design System API endpoints (Screen 1)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import AsyncIterator, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from app.config import settings
from app.db import Database
from app.schemas.design_system import DesignSystem, DesignSystemPatchRequest, LearnedPreference
from app.schemas.events import format_sse
from app.services.brand_analyzer import synthesize_design_system
from app.services.color_math import contrast_ratio
from app.services.documents import ParsedDocument, parse_uploaded_file
from app.services.harvester import harvest_website
from app.services.url_guard import UnsafeURLError

router = APIRouter(prefix="/api", tags=["brands"])


def _get_db(request: Request) -> Database:
    return request.app.state.db


@router.get("/brands", response_model=list[DesignSystem])
def list_brands(request: Request) -> list[DesignSystem]:
    return _get_db(request).list_brands()


@router.get("/brands/{brand_id}", response_model=DesignSystem)
def get_brand(brand_id: str, request: Request) -> DesignSystem:
    ds = _get_db(request).get_brand(brand_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Brand not found.")
    return ds


@router.delete("/brands/{brand_id}")
def delete_brand(brand_id: str, request: Request) -> dict[str, bool]:
    deleted = _get_db(request).delete_brand(brand_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Brand not found.")
    return {"deleted": True}


@router.post("/brands/extract")
async def extract_brand_stream(
    request: Request,
    website_url: str = Form(...),
    files: list[UploadFile] = File(default=[]),
) -> StreamingResponse:
    """Ingest website URL + optional PDF/HTML/image documents and stream extraction stages via SSE."""
    db = _get_db(request)

    # Read uploaded files up-front before returning StreamingResponse (UploadFile closes after handler exits)
    uploaded_payloads: list[tuple[str, Optional[str], bytes]] = []
    for f in files:
        if not f.filename:
            continue
        data = await f.read()
        if data:
            uploaded_payloads.append((f.filename, f.content_type, data))

    async def event_generator() -> AsyncIterator[str]:
        try:
            yield format_sse(
                "stage",
                {"step": "validate", "label": "Validating URL & uploaded brand files..."},
            )
            parsed_docs: list[ParsedDocument] = []
            for fname, ctype, raw in uploaded_payloads:
                parsed_docs.append(parse_uploaded_file(fname, ctype, raw))

            if parsed_docs:
                yield format_sse(
                    "stage",
                    {
                        "step": "documents",
                        "label": f"Parsed {len(parsed_docs)} brand document(s) ({', '.join(d.filename for d in parsed_docs)}).",
                    },
                )

            yield format_sse(
                "stage",
                {
                    "step": "harvest",
                    "label": f"Inspecting live DOM computed styles, fonts, assets, and screenshot from {website_url}...",
                },
            )
            harvest = await harvest_website(website_url)

            yield format_sse(
                "stage",
                {
                    "step": "synthesize",
                    "label": (
                        f"Synthesizing structured Design System with {settings.gemini_brand_model} "
                        f"({len(harvest.assets)} verified web assets, method={harvest.scrape_method})..."
                    ),
                },
            )
            ds, usage = await synthesize_design_system(harvest, parsed_docs)
            saved = db.save_brand(ds)
            session = db.create_session(saved.brand_id, title=f"{saved.brand_name} — Campaign 1")

            yield format_sse(
                "design_system.ready",
                {
                    "brand": saved.model_dump(),
                    "default_session": session.model_dump(),
                    "usage": usage.model_dump(),
                },
            )
        except UnsafeURLError as exc:
            yield format_sse("error", {"message": str(exc)})
        except ValueError as exc:
            yield format_sse("error", {"message": str(exc)})
        except asyncio.CancelledError:
            return
        except Exception as exc:
            yield format_sse("error", {"message": f"Brand extraction failed: {exc}"})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.patch("/brands/{brand_id}", response_model=DesignSystem)
def update_brand_design_system(
    brand_id: str,
    patch: DesignSystemPatchRequest,
    request: Request,
) -> DesignSystem:
    """Allow the user to edit/override extracted Design System tokens before Studio."""
    db = _get_db(request)
    ds = db.get_brand(brand_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Brand not found.")

    update_data = patch.model_dump(exclude_none=True)
    merged = ds.model_copy(update=update_data)

    # Recompute deterministic WCAG metrics after user edits
    merged.wcag_body_contrast = contrast_ratio(
        merged.palette.text_primary.hex, merged.palette.background.hex
    )
    merged.wcag_cta_contrast = contrast_ratio(
        merged.palette.cta_text.hex, merged.palette.cta_background.hex
    )
    return db.save_brand(merged)


@router.post("/brands/{brand_id}/preferences", response_model=DesignSystem)
def add_brand_preference(
    brand_id: str,
    pref: LearnedPreference,
    request: Request,
) -> DesignSystem:
    updated = _get_db(request).add_learned_preference(brand_id, pref)
    if not updated:
        raise HTTPException(status_code=404, detail="Brand not found.")
    return updated


@router.delete("/brands/{brand_id}/preferences/{pref_id}", response_model=DesignSystem)
def delete_brand_preference(
    brand_id: str,
    pref_id: str,
    request: Request,
) -> DesignSystem:
    updated = _get_db(request).remove_learned_preference(brand_id, pref_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Brand not found.")
    return updated


@router.get("/assets/{filename}")
def serve_uploaded_asset(filename: str) -> FileResponse:
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    target = Path(settings.uploads_dir) / filename
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Asset not found.")
    return FileResponse(target)
