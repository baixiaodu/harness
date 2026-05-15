"""Lightweight distributed tracing for Ralph story execution.

No external dependencies (no Jaeger/Zipkin/OpenTelemetry).
Traces are written as JSON Lines to logs/traces.jsonl.

Each trace represents one Ralph iteration or one story execution.
Spans capture bottleneck-prone operations: prompt assembly, tool execution,
state updates, git operations, overseer checks, plugin hooks.

Bash integration:
    python3 lib/cli.py trace_start "$TRACE_FILE" \
      --input '{"trace_id":"...","span_id":"...","parent_id":"...","name":"...","attributes":{}}'
    python3 lib/cli.py trace_end "$TRACE_FILE" \
      --input '{"trace_id":"...","span_id":"...","attributes":{}}'
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class Span:
    trace_id: str
    span_id: str
    parent_id: str | None
    name: str
    start_ts: str
    end_ts: str | None = None
    duration_ms: int | None = None
    attributes: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("attributes", None)
        if self.attributes:
            d["attributes"] = self.attributes
        return {k: v for k, v in d.items() if v is not None}


# ---------------------------------------------------------------------------
# Span store (in-memory + append-only JSONL)
# ---------------------------------------------------------------------------


_ACTIVE_SPANS: dict[str, Span] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat()


def _now_epoch_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def start_span(
    trace_id: str,
    span_id: str,
    parent_id: str | None,
    name: str,
    attributes: dict[str, Any] | None = None,
    trace_file: Path | None = None,
) -> Span:
    """Start a new span and persist it so end_span can find it across processes."""
    span = Span(
        trace_id=trace_id,
        span_id=span_id,
        parent_id=parent_id,
        name=name,
        start_ts=_now_iso(),
        attributes=attributes or {},
    )
    _ACTIVE_SPANS[span_id] = span
    if trace_file:
        _append_trace(trace_file, span)
    return span


def end_span(
    trace_id: str,
    span_id: str,
    attributes: dict[str, Any] | None = None,
    trace_file: Path | None = None,
) -> Span | None:
    """End a span, compute duration, merge attributes, and persist.

    Looks up the span in memory first, then falls back to the trace file
    (span may have been started by a different Python process).
    """
    span = _ACTIVE_SPANS.pop(span_id, None)

    if span is None and trace_file:
        span = _find_pending_span(trace_file, span_id)

    if span is None:
        span = Span(
            trace_id=trace_id,
            span_id=span_id,
            parent_id=None,
            name="unknown",
            start_ts=_now_iso(),
        )

    span.end_ts = _now_iso()
    start_ms = int(datetime.fromisoformat(span.start_ts).timestamp() * 1000)
    span.duration_ms = _now_epoch_ms() - start_ms

    if attributes:
        span.attributes.update(attributes)

    if trace_file:
        _append_trace(trace_file, span)

    return span


def _find_pending_span(trace_file: Path, span_id: str) -> Span | None:
    """Find a span in the trace file that was started but not yet ended."""
    if not trace_file.exists():
        return None
    try:
        with trace_file.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if obj.get("span_id") == span_id and obj.get("end_ts") is None:
                    return Span(
                        trace_id=obj.get("trace_id", ""),
                        span_id=obj.get("span_id", ""),
                        parent_id=obj.get("parent_id"),
                        name=obj.get("name", "unknown"),
                        start_ts=obj.get("start_ts", _now_iso()),
                        attributes=obj.get("attributes", {}),
                    )
    except (OSError, IOError):
        pass
    return None


def _append_trace(trace_file: Path, span: Span) -> None:
    """Append a span as JSON Line."""
    trace_file.parent.mkdir(parents=True, exist_ok=True)
    with trace_file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(span.to_json(), ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------


def read_spans(trace_file: Path, trace_id: str | None = None) -> list[dict[str, Any]]:
    """Read all spans from trace file, optionally filtered by trace_id.

    Deduplicates: when a span_id appears both as a pending start record
    (end_ts: null) and a completed record, keeps only the completed one.
    """
    if not trace_file.exists():
        return []

    raw: list[dict[str, Any]] = []
    with trace_file.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if trace_id is None or obj.get("trace_id") == trace_id:
                raw.append(obj)

    # Deduplicate by span_id: prefer completed (end_ts not null) over pending
    by_id: dict[str, dict[str, Any]] = {}
    for obj in raw:
        sid = obj.get("span_id", "")
        existing = by_id.get(sid)
        if existing is None:
            by_id[sid] = obj
        elif obj.get("end_ts") is not None and existing.get("end_ts") is None:
            by_id[sid] = obj

    return list(by_id.values())


def build_trace_tree(spans: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a parent-child tree from flat spans."""
    by_id: dict[str, dict[str, Any]] = {}
    for s in spans:
        s["children"] = []
        by_id[s["span_id"]] = s

    roots: list[dict[str, Any]] = []
    for s in spans:
        parent_id = s.get("parent_id")
        if parent_id and parent_id in by_id:
            by_id[parent_id]["children"].append(s)
        else:
            roots.append(s)

    return {"roots": roots, "span_count": len(spans)}


def get_story_trace_summary(trace_file: Path, story_id: str) -> dict[str, Any]:
    """Aggregate timing summary for a given story across all traces."""
    spans = read_spans(trace_file)
    story_spans = [s for s in spans if s.get("attributes", {}).get("story_id") == story_id]

    if not story_spans:
        return {"story_id": story_id, "total_iterations": 0}

    iterations = set()
    total_duration_ms = 0
    name_durations: dict[str, list[int]] = {}

    for s in story_spans:
        iterations.add(s.get("attributes", {}).get("iteration", 0))
        d = s.get("duration_ms")
        if d:
            total_duration_ms += d
            name_durations.setdefault(s["name"], []).append(d)

    avg_by_name = {
        name: sum(durations) // len(durations)
        for name, durations in name_durations.items()
    }

    return {
        "story_id": story_id,
        "total_iterations": len(iterations),
        "total_duration_ms": total_duration_ms,
        "avg_duration_ms_by_span": avg_by_name,
    }
