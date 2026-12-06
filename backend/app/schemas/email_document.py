"""Block-addressed Email Document, Reasoning, QA, and Studio Chat schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.services.cost_tracker import TokenUsage

BlockType = Literal[
    "header",
    "hero",
    "body_copy",
    "offer_banner",
    "product_grid",
    "feature_list",
    "testimonial",
    "cta_band",
    "divider",
    "footer",
]


class EmailEnvelope(BaseModel):
    subject_line: str
    preheader_text: str = ""
    from_name_suggestion: str = ""
    reasoning: str = ""
    design_rules_applied: list[str] = Field(default_factory=list)


class BlockReasoning(BaseModel):
    why_visual: str = ""
    why_copy: str = ""
    tokens_used: list[str] = Field(default_factory=list)
    brand_citations: list[str] = Field(default_factory=list)


class EmailBlock(BaseModel):
    block_id: str
    block_type: BlockType
    label: str
    html_fragment: str
    reasoning: BlockReasoning = Field(default_factory=BlockReasoning)


class QAIssue(BaseModel):
    severity: Literal["error", "warning", "info"]
    code: str
    block_id: Optional[str] = None
    message: str


class QAReport(BaseModel):
    passed: bool = True
    email_width_px: int = 600
    inline_css_applied: bool = True
    broken_images_replaced: int = 0
    min_contrast_ratio: Optional[float] = None
    horizontal_overflow_px: Optional[int] = None
    issues: list[QAIssue] = Field(default_factory=list)


class EmailDocument(BaseModel):
    version: int = 1
    envelope: EmailEnvelope
    blocks: list[EmailBlock] = Field(default_factory=list)
    compiled_html: str = ""
    qa_report: QAReport = Field(default_factory=QAReport)
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class TurnTrace(BaseModel):
    mode: Literal["create", "patch"]
    model: str
    thought_summary: str = ""
    ops_applied: list[str] = Field(default_factory=list)
    brand_conflict_notes: list[str] = Field(default_factory=list)
    learned_preferences: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    usage: TokenUsage = Field(default_factory=TokenUsage)


class ChatMessage(BaseModel):
    id: str
    session_id: str
    role: Literal["user", "assistant"]
    content: str
    email_version: Optional[int] = None
    trace: Optional[TurnTrace] = None
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class SessionSummary(BaseModel):
    session_id: str
    brand_id: str
    title: str
    current_version: int
    created_at: str
    updated_at: str


class SessionStateResponse(BaseModel):
    session: SessionSummary
    brand: dict
    messages: list[ChatMessage]
    current_document: Optional[EmailDocument] = None
    versions: list[int] = Field(default_factory=list)
