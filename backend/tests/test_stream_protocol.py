import json

from app.services.stream_protocol import IncrementalOpParser


def test_incremental_parser_emits_early_block_start_and_parses_chunked_ndjson() -> None:
    op1 = {
        "op": "set_envelope",
        "subject_line": "Black Friday: 20% Off",
        "preheader_text": "Quietly crafted essentials.",
        "reasoning": "Matches editorial tone.",
    }
    op2 = {
        "op": "upsert_block",
        "block_id": "hero-black-friday",
        "block_type": "hero",
        "label": "Hero Banner",
        "html_fragment": '<table role="presentation" width="100%"><tr><td>20% off today</td></tr></table>',
        "reasoning": {"why_visual": "Uses primary palette", "why_copy": "Calm headline"},
    }
    raw_stream = f"```ndjson\n{json.dumps(op1)}\n{json.dumps(op2)}\n```"

    parser = IncrementalOpParser()
    seen_starts: list[str] = []
    seen_ops: list[dict] = []

    # Feed tiny 11-char chunks to simulate token streaming
    for i in range(0, len(raw_stream), 11):
        for sig in parser.feed(raw_stream[i : i + 11]):
            if sig.kind == "block_started" and sig.block_id:
                seen_starts.append(sig.block_id)
                # Must fire BEFORE the full upsert_block object finishes
                assert len(seen_ops) == 1
            elif sig.kind == "op_ready" and sig.op:
                seen_ops.append(sig.op)

    assert seen_starts == ["hero-black-friday"]
    assert len(seen_ops) == 2
    assert seen_ops[0]["op"] == "set_envelope"
    assert seen_ops[1]["block_id"] == "hero-black-friday"


def test_incremental_parser_recovers_after_malformed_frame() -> None:
    bad_then_good = (
        'Preamble text ignored\n'
        '{"op": "upsert_block", broken_json}\n'
        '{\n  "op": "assistant_message",\n  "text": "Updated hero block."\n}'
    )
    parser = IncrementalOpParser()
    signals = parser.feed(bad_then_good)
    errors = [s for s in signals if s.kind == "parse_error"]
    ops = [s.op for s in signals if s.kind == "op_ready" and s.op]

    assert len(errors) == 1
    assert len(ops) == 1
    assert ops[0]["op"] == "assistant_message"
    assert ops[0]["text"] == "Updated hero block."
