"""追踪状态 TypedDict——与 AttributionState 风格一致（total=False，字段逐可选）。

设计参考：.trae/specs/add-multi-step-tracking/spec.md §追踪报告结构
和 .trae/specs/add-multi-step-tracking/tasks.md Task 1。
"""

from __future__ import annotations

from typing import Annotated, TypedDict


class TrackState(TypedDict, total=False):
    # ---- 输入 ----
    intent: Annotated[str, "用户原始意图"]
    target: Annotated[
        dict | None,
        """识别到的业务对象：{"type": "po|grn|material", "ref": "...", "ambiguous": bool}。
        模糊匹配多候选时 ambiguous=True, ref=None, candidates=[...]""",
    ]

    # ---- 控制 ----
    steps: Annotated[int, "当前步数，从 0 开始"]
    max_steps: Annotated[int, "最大步数，默认 10"]

    # ---- 中间产物 ----
    action: Annotated[dict, "think/plan 节点产出的动作 JSON，act 消费"]
    observations: Annotated[list[str], "每步自然语言总结"]
    tool_call_history: Annotated[
        list[dict],
        """审计级调用流水：[{step, tool, args, result, ok, duration_ms}]。
        Task 2 的 act 节点并行写入，记录顺序即调用顺序。""",
    ]
    timeline: Annotated[list[dict], "时间线事件：[{time, event, source}]"]
    blockers: Annotated[list[dict], "阻断点：[{step, detail}]"]
    next_actions: Annotated[list[str], "建议下一步动作"]

    # ---- 输出 ----
    status: Annotated[
        str,
        '"running"|"traced"|"partial"|"unresolved"|"ambiguous"',
    ]
    summary: Annotated[str, "追踪报告一句话总结"]
    errors: Annotated[list[str], "运行时错误"]

    # ---- 审计 ----
    user_id: Annotated[int | None, "审计用户 ID"]
    run_id: Annotated[str | None, "审计 run 标识"]
