"""领域事件信封解析。字段契约见设计 15.1；消费方按 event_id 幂等。

Java 侧 DomainEvent 由 Jackson 默认命名序列化，线上消息键是 camelCase
（eventId / eventType / occurredAt / aggregateId）；这里同时接受设计文档
里的 snake_case 写法，两种键名都能解析。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


class EnvelopeError(ValueError):
    pass


SUPPORTED_EVENTS = {"erp.po.approved", "erp.grn.posted", "erp.invoice.received",
                    "erp.stock.snapshot"}


@dataclass
class EventEnvelope:
    event_id: UUID
    event_type: str
    occurred_at: datetime
    source: str
    aggregate_id: str
    version: int
    payload: dict = field(default_factory=dict)


def _pick(data: dict, *names: str):
    for name in names:
        if name in data:
            return data[name]
    raise KeyError(names[0])


def parse_envelope(raw: bytes) -> EventEnvelope:
    try:
        data = json.loads(raw)
    except Exception as exc:
        raise EnvelopeError(f"invalid json: {exc}") from exc
    if not isinstance(data, dict):
        raise EnvelopeError("envelope must be a json object")
    try:
        occurred = str(_pick(data, "occurredAt", "occurred_at"))
        envelope = EventEnvelope(
            event_id=UUID(str(_pick(data, "eventId", "event_id"))),
            event_type=str(_pick(data, "eventType", "event_type")),
            occurred_at=datetime.fromisoformat(occurred.replace("Z", "+00:00")),
            source=str(data.get("source", "")),
            aggregate_id=str(_pick(data, "aggregateId", "aggregate_id")),
            version=int(data.get("version", 1)),
            payload=dict(data.get("payload") or {}),
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise EnvelopeError(f"missing/invalid field: {exc}") from exc
    if envelope.version < 1:
        raise EnvelopeError("version must be >= 1")
    return envelope
