from __future__ import annotations

from typing import Annotated, TypedDict

from app.events.envelope import EventEnvelope
from app.attribution.rules import RuleHit


class AttributionState(TypedDict, total=False):
    envelope: EventEnvelope
    rule_hit: RuleHit
    skill_md: str
    observations: Annotated[list[str], "每步工具结果的压缩文本"]
    tool_calls: Annotated[list[dict], "审计用的调用流水"]
    action: dict          # think 产出的 JSON 动作，act 消费
    steps: int
    report: dict          # synthesize 产出
    check_errors: list[str]
