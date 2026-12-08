"""Studio Session, Streaming Generation/Editing, Version History, Export, and Visual QA routes (Screen 2)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel

from app.db import Database
from app.schemas.email_document import EmailDocument, SessionStateResponse, SessionSummary
from app.schemas.events import format_sse
from app.services.email_compiler import compile_email_document
from app.services.studio_agent import stream_studio_turn
from app.services.visual_verifier import RenderVerificationResult, verify_email_render

router = APIRouter(prefix="/api", tags=["studio"])


def _get_db(request: Request) -> Database:
    return request.app.state.db


class CreateSessionRequest(BaseModel):
    brand_id: str
    title: str = "New Email Campaign"


class StudioMessageRequest(BaseModel):
    message: str
    model: str | None = None
    target_block_id: str | None = None
    target_block_ids: list[str] | None = None
    base_version: int | None = None


@router.post("/sessions", response_model=SessionSummary)
def create_session(payload: CreateSessionRequest, request: Request) -> SessionSummary:
    db = _get_db(request)
    if not db.get_brand(payload.brand_id):
        raise HTTPException(status_code=404, detail="Brand not found.")
    return db.create_session(payload.brand_id, title=payload.title)


@router.get("/brands/{brand_id}/sessions", response_model=list[SessionSummary])
def list_brand_sessions(brand_id: str, request: Request) -> list[SessionSummary]:
    return _get_db(request).list_sessions_for_brand(brand_id)


@router.get("/sessions/{session_id}", response_model=SessionStateResponse)
def get_session_state(
    session_id: str,
    request: Request,
    version: int | None = Query(default=None),
) -> SessionStateResponse:
    db = _get_db(request)
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")
    brand = db.get_brand(session.brand_id)
    if not brand:
        raise HTTPException(status_code=404, detail="Brand not found.")
    doc = db.get_email_version(session_id, version=version)
    return SessionStateResponse(
        session=session,
        brand=brand.model_dump(),
        messages=db.list_messages(session_id),
        current_document=doc,
        versions=db.list_email_versions(session_id),
    )


@router.get("/sessions/{session_id}/versions/{version}", response_model=EmailDocument)
def get_email_version(session_id: str, version: int, request: Request) -> EmailDocument:
    doc = _get_db(request).get_email_version(session_id, version=version)
    if not doc:
        raise HTTPException(status_code=404, detail="Email version not found.")
    return doc


@router.post("/sessions/{session_id}/messages")
async def stream_session_message(
    session_id: str,
    payload: StudioMessageRequest,
    request: Request,
) -> StreamingResponse:
    db = _get_db(request)
    if not payload.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    if not db.get_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found.")

    merged_targets: list[str] = list(payload.target_block_ids or [])
    if payload.target_block_id and payload.target_block_id not in merged_targets:
        merged_targets.append(payload.target_block_id)

    async def event_generator() -> AsyncIterator[str]:
        async for ev_name, ev_data in stream_studio_turn(
            db=db,
            session_id=session_id,
            user_message=payload.message.strip(),
            model_override=payload.model,
            target_block_ids=merged_targets or None,
            base_version=payload.base_version,
        ):
            if await request.is_disconnected():
                break
            yield format_sse(ev_name, ev_data)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/sessions/{session_id}/export", response_class=HTMLResponse)
def export_standalone_html(
    session_id: str,
    request: Request,
    version: int | None = Query(default=None),
) -> HTMLResponse:
    db = _get_db(request)
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")
    ds = db.get_brand(session.brand_id)
    doc = db.get_email_version(session_id, version=version)
    if not ds or not doc:
        raise HTTPException(status_code=404, detail="No generated email found for export.")

    standalone = compile_email_document(
        doc.envelope, doc.blocks, ds, version=doc.version, standalone_export=True
    )
    ascii_brand = (
        unicodedata.normalize("NFKD", ds.brand_name or "email")
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    safe_slug = re.sub(r"[^a-z0-9]+", "-", ascii_brand).strip("-") or "email"
    filename = f"{safe_slug}-v{doc.version}.html"
    return HTMLResponse(
        content=standalone.compiled_html,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/sessions/{session_id}/verify", response_model=RenderVerificationResult)
async def verify_session_email(
    session_id: str,
    request: Request,
    version: int | None = Query(default=None),
    include_visual_audit: bool = Query(default=True),
) -> RenderVerificationResult:
    db = _get_db(request)
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")
    ds = db.get_brand(session.brand_id)
    doc = db.get_email_version(session_id, version=version)
    if not ds or not doc:
        raise HTTPException(status_code=404, detail="No email found to verify.")

    return await verify_email_render(doc, ds, include_visual_audit=include_visual_audit)
