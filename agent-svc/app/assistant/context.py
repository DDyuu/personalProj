"""对话式助手的单轮执行上下文。

工具、审计、引用收集都挂在同一个上下文上：一次提问只对应一个 run_id，
seq 由上下文统一分配，避免每个工具各起一个 run。
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from app.audit.client import AuditClient
from app.mcp.principal import Principal

logger = logging.getLogger(__name__)


@dataclass
class ToolRecord:
    seq: int
    tool: str
    args: dict
    ok: bool
    duration_ms: int
    row_count: int | None = None


@dataclass
class Citation:
    type: str
    ref: str
    note: str = ""
    content: str = ""


@dataclass
class AssistantContext:
    principal: Principal
    run_id: str
    audit: AuditClient | None = None
    deadline: float = 0.0

    _seq: itertools.count = field(default_factory=lambda: itertools.count(1))
    _lock: threading.Lock = field(default_factory=threading.Lock)
    records: list[ToolRecord] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)

    def next_seq(self) -> int:
        with self._lock:
            return next(self._seq)

    def expired(self) -> bool:
        return self.deadline > 0 and time.monotonic() >= self.deadline

    def add_citation(self, type_: str, ref: str, note: str = "",
                     content: str = "") -> None:
        ref = (ref or "").strip()
        if not ref:
            return
        if any(c.type == type_ and c.ref == ref for c in self.citations):
            return
        self.citations.append(Citation(type_, ref, note, content[:300]))

    def record(self, tool: str, args: dict, ok: bool,
               duration_ms: int, row_count: int | None = None) -> None:
        seq = self.next_seq()
        self.records.append(ToolRecord(seq, tool, args, ok, duration_ms, row_count))
        if self.audit is None:
            return
        try:
            self.audit.tool_call(
                self.run_id, self.principal.user_id, seq, tool, args,
                duration_ms, ok, mode="interactive",
            )
        except Exception:  # noqa: BLE001
            logger.warning("助手审计 tool_call 失败", exc_info=True)


def as_dict(record: ToolRecord) -> dict[str, Any]:
    return {
        "seq": record.seq,
        "tool": record.tool,
        "args": record.args,
        "ok": record.ok,
        "duration_ms": record.duration_ms,
        "row_count": record.row_count,
    }
