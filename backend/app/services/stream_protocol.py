"""Brace-balanced incremental JSON operation parser for streaming LLM Studio turns."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

BLOCK_ID_RE = re.compile(r'"block_id"\s*:\s*"([^"\\]+)"')
BLOCK_LABEL_RE = re.compile(r'"label"\s*:\s*"([^"\\]+)"')
BLOCK_TYPE_RE = re.compile(r'"block_type"\s*:\s*"([^"\\]+)"')
OP_RE = re.compile(r'"op"\s*:\s*"([^"\\]+)"')
HTML_FRAG_START_RE = re.compile(r'"html_fragment"\s*:\s*"')


@dataclass
class ParsedStreamSignal:
    kind: Literal["block_started", "block_html_progress", "op_ready", "parse_error"]
    op: Optional[dict[str, Any]] = None
    block_id: Optional[str] = None
    block_type: Optional[str] = None
    label: Optional[str] = None
    chars_received: int = 0
    error: Optional[str] = None


@dataclass
class IncrementalOpParser:
    """Extracts complete top-level JSON objects from a token stream.

    Tolerates markdown code fences, stray prose, single-line NDJSON, and
    multi-line pretty-printed JSON objects while emitting early signals as soon
    as a block_id starts streaming inside an upsert_block frame.
    """

    in_string: bool = False
    escape: bool = False
    depth: int = 0
    buf: list[str] = field(default_factory=list)
    _emitted_start_for_current: bool = False
    _last_progress_chars: int = 0

    def _reset_object(self) -> None:
        self.in_string = False
        self.escape = False
        self.depth = 0
        self.buf = []
        self._emitted_start_for_current = False
        self._last_progress_chars = 0

    def _try_parse_json(self, raw: str) -> tuple[Optional[dict[str, Any]], Optional[str]]:
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                return obj, None
            return None, "Expected JSON object"
        except json.JSONDecodeError:
            # Retry with strict=False to tolerate raw control chars (newlines) inside HTML strings
            try:
                obj = json.loads(raw, strict=False)
                if isinstance(obj, dict):
                    return obj, None
                return None, "Expected JSON object"
            except json.JSONDecodeError as exc:
                return None, f"Malformed JSON frame: {exc.msg}"

    def feed(self, chunk: str) -> list[ParsedStreamSignal]:
        signals: list[ParsedStreamSignal] = []
        if not chunk:
            return signals

        for ch in chunk:
            if self.depth == 0:
                if ch == "{":
                    self.depth = 1
                    self.buf = ["{"]
                    self.in_string = False
                    self.escape = False
                    self._emitted_start_for_current = False
                    self._last_progress_chars = 0
                continue

            self.buf.append(ch)
            if self.in_string:
                if self.escape:
                    self.escape = False
                elif ch == "\\":
                    self.escape = True
                elif ch == '"':
                    self.in_string = False
            else:
                if ch == '"':
                    self.in_string = True
                elif ch == "{":
                    self.depth += 1
                elif ch == "}":
                    self.depth -= 1
                    if self.depth == 0:
                        raw_obj = "".join(self.buf)
                        parsed, err = self._try_parse_json(raw_obj)
                        if parsed is not None:
                            signals.append(ParsedStreamSignal(kind="op_ready", op=parsed))
                        else:
                            signals.append(
                                ParsedStreamSignal(kind="parse_error", error=err or "Invalid JSON")
                            )
                        self._reset_object()

        # Check mid-object early block detection so the UI highlights the section immediately
        if self.depth > 0 and self.buf:
            partial = "".join(self.buf)
            if not self._emitted_start_for_current:
                op_m = OP_RE.search(partial)
                if op_m and op_m.group(1) == "upsert_block":
                    bid_m = BLOCK_ID_RE.search(partial)
                    if bid_m:
                        label_m = BLOCK_LABEL_RE.search(partial)
                        btype_m = BLOCK_TYPE_RE.search(partial)
                        self._emitted_start_for_current = True
                        signals.append(
                            ParsedStreamSignal(
                                kind="block_started",
                                block_id=bid_m.group(1),
                                block_type=btype_m.group(1) if btype_m else None,
                                label=label_m.group(1) if label_m else bid_m.group(1),
                            )
                        )
            else:
                # Report incremental streaming progress while HTML fragment streams in
                frag_m = HTML_FRAG_START_RE.search(partial)
                if frag_m:
                    html_len = len(partial) - frag_m.end()
                    if html_len - self._last_progress_chars >= 180:
                        self._last_progress_chars = html_len
                        bid_m = BLOCK_ID_RE.search(partial)
                        label_m = BLOCK_LABEL_RE.search(partial)
                        signals.append(
                            ParsedStreamSignal(
                                kind="block_html_progress",
                                block_id=bid_m.group(1) if bid_m else None,
                                label=label_m.group(1) if label_m else None,
                                chars_received=html_len,
                            )
                        )

        return signals
