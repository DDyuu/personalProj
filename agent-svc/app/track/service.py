"""追踪编排服务：歧义检查 → 审计 → LangGraph 子图 → 超时保护 → 报告输出。"""

from __future__ import annotations

import concurrent.futures as cf
import logging
import re
import uuid
from typing import Any

from app.track.graph import build_graph
from app.track.state import TrackState
from app.track.tools import TrackTools

logger = logging.getLogger(__name__)

# 业务对象标识正则：PO-/GRN-/MAT- 前缀 + 可选数字（支持多段如 PO-2024-0157）
_REF_PATTERNS = [
    ("po", re.compile(r"(?i)po[-_\s]?\d{2,}(?:[-_\s]?\d+)*")),
    ("grn", re.compile(r"(?i)grn[-_\s]?\d{2,}(?:[-_\s]?\d+)*")),
    ("material", re.compile(r"(?i)mat[-_\s]?\d{2,}(?:[-_\s]?\d+)*")),
]


def _extract_ref(intent: str) -> dict | None:
    """从 intent 文本里提取业务对象标识。

    Returns:
        {"type": "...", "ref": "..."} 或 None。
    """
    if not intent:
        return None
    for obj_type, pattern in _REF_PATTERNS:
        m = pattern.search(intent)
        if m:
            raw = m.group(0).replace("_", "-").replace(" ", "-")
            # 规范化：去掉连字符后的空格、统一大写前缀
            return {"type": obj_type, "ref": raw}
    return None


class TrackService:
    """追踪编排：歧义判定 → 启动子图 → 超时保护 → 返回报告 dict。"""

    def __init__(
        self,
        llm: Any,
        tools: TrackTools,
        audit: Any | None = None,
        max_steps: int = 10,
        total_timeout: float = 30.0,
        timeout_each_tool: float = 15.0,
    ) -> None:
        self._llm = llm
        self._tools = tools
        self._audit = audit
        self._max_steps = max_steps
        self._total_timeout = total_timeout
        self._graph = build_graph(llm, tools, max_steps=max_steps)

    # ---------- 歧义检查 ----------

    def _resolve_target(self, intent: str, target_ref: str | None) -> dict:
        """确定追踪目标。

        - target_ref 参数优先（显式指定）
        - target_ref 为空则从 intent 提取
        - 都没有 → 返回 ambiguous 候选
        """
        ref_text = (target_ref or "").strip()
        if ref_text:
            extracted = _extract_ref(ref_text)
            if extracted:
                return extracted
            # target_ref 给了但格式不匹配——当原始值处理
            for obj_type in ("po", "grn", "material"):
                if obj_type in ref_text.lower():
                    return {"type": obj_type, "ref": ref_text}
            return {"type": "unknown", "ref": ref_text}

        extracted = _extract_ref(intent)
        if extracted:
            return extracted

        # 没有找到任何标识 → 返回 ambiguous + 空候选
        return {"type": "unknown", "ref": None, "ambiguous": True, "candidates": []}

    def _check_ambiguous(self, target: dict, intent: str) -> dict:
        """对疑似不完整的标识做快速候选查询。

        规则：
        - target.ref 包含数字但少于 6 位 → 用 query_semantic 查候选
        - target.ref 里有通配符 * 或 ? → 查候选
        - 返回含 candidates 的 target dict；若候选 > 1 则 ambiguous=True
        """
        ref = target.get("ref")
        if not ref:
            return target

        short_ref = re.sub(r"\D", "", ref)  # 只留数字
        has_wildcard = "*" in ref or "?" in ref

        if len(short_ref) >= 6 and not has_wildcard:
            # 标识够完整，不需要候选
            return target

        # 查候选——根据 type 决定视图
        obj_type = target.get("type", "po")
        if obj_type == "po":
            view = "sem.v_purchase_order"
            filters = [{"column": "po_no", "op": "LIKE",
                        "value": f"%{short_ref}%" if short_ref else ref}]
        elif obj_type == "grn":
            view = "sem.v_receipt"
            filters = [{"column": "grn_no", "op": "LIKE",
                        "value": f"%{short_ref}%" if short_ref else ref}]
        else:
            return target  # material 不做候选查询

        try:
            result = self._tools.query_semantic("pre-check", view=view,
                                                filters=filters, limit=10)
            rows = result.get("rows") or []
        except Exception as exc:
            logger.warning("歧义候选查询失败: %s", exc)
            rows = []

        if len(rows) > 1:
            return {**target, "ambiguous": True,
                    "candidates": [{
                        "ref": r.get("po_no") or r.get("grn_no") or str(r),
                        "label": r.get("po_no") or r.get("grn_no") or str(r),
                    } for r in rows[:10]]}
        elif len(rows) == 1:
            # 唯一匹配 → 不用 ambiguous
            match_row = rows[0]
            match_ref = (match_row.get("po_no") or match_row.get("grn_no") or ref)
            return {**target, "ref": match_ref}

        return target  # 没找到候选，也不用 ambiguous

    # ---------- 主入口 ----------

    def run(self, intent: str, target_ref: str | None = None,
            user_id: int | None = None,
            data_scope: str | None = None) -> dict:
        run_id = str(uuid.uuid4())

        # 1. 歧义检查
        target = self._resolve_target(intent, target_ref)
        if not target.get("ambiguous"):
            target = self._check_ambiguous(target, intent)

        # 歧义 → 直接返回 candidates，不启动子图
        if target.get("ambiguous"):
            return self._ambiguous_report(target, run_id, user_id)

        # 2. 审计 start_run
        self._audit_start(run_id, user_id, intent)

        # 3. 组装 state
        state: TrackState = {
            "intent": intent,
            "target": target,
            "steps": 0,
            "max_steps": self._max_steps,
            "user_id": user_id,
            "run_id": run_id,
        }

        # 4. 启动子图 + 超时保护
        try:
            final_state = self._invoke_with_timeout(state)
            report = self._to_report(final_state, target)
        except Exception:
            self._audit_finish(run_id, "failed")
            raise

        # 5. 组装报告 dict
        self._audit_finish(
            run_id, "success" if report.get("status") == "traced" else "interrupted")
        return report

    # ---------- 内部 helper ----------

    def _ambiguous_report(self, target: dict, run_id: str, user_id: int | None) -> dict:
        candidates = target.get("candidates") or []
        self._audit_start(run_id, user_id, "ambiguous")
        self._audit_finish(run_id, "success")
        return {
            "run_id": run_id,
            "status": "ambiguous",
            "target": target,
            "candidates": candidates,
            "timeline": [],
            "blockers": [{"step": "歧义澄清",
                          "detail": "存在多个候选目标，需用户明确选择"}],
            "next_actions": ["请从候选列表中选择具体的 PO/GRN/物料编号"],
            "summary": "目标标识不唯一",
            "tool_call_history": [],
        }

    def _audit_start(self, run_id: str, user_id: int | None, intent: str) -> None:
        if self._audit is None:
            return
        try:
            # agent_run.mode 只允许 interactive/scheduled/mcp；
            # 追踪是用户发起的交互式请求，用 interactive 而不是自造的 track。
            self._audit.start_run(run_id, user_id or 0, mode="interactive")
        except Exception as exc:
            logger.warning("审计 start_run 失败: %s", exc)

    def _audit_finish(self, run_id: str, status: str) -> None:
        if self._audit is None:
            return
        try:
            self._audit.finish_run(run_id, status)
        except Exception as exc:
            logger.warning("审计 finish_run 失败: %s", exc)

    def _invoke_with_timeout(self, state: TrackState) -> TrackState:
        """调用 LangGraph，超时则返回 partial 兜底 state。"""
        with cf.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self._graph.invoke, state)
            try:
                return future.result(timeout=self._total_timeout)
            except cf.TimeoutError:
                logger.warning("TrackService run 超时 (%ss), 返回 partial",
                               self._total_timeout)
                # 线程无法强杀，让它在后台跑完，但我们返回 partial
                partial: TrackState = {
                    **state,
                    "status": "partial",
                    "summary": f"追踪在 {self._total_timeout}s 内未完成（超时）",
                    "timeline": [],
                    "blockers": [{"step": "timeout",
                                  "detail": f"子图执行超时 {self._total_timeout}s"}],
                    "next_actions": ["提高 total_timeout 或人工复核 tool_call_history"],
                }
                return partial
            except Exception as exc:  # noqa: BLE001
                logger.error("TrackService graph.invoke 异常: %s", exc)
                raise RuntimeError(f"追踪子图执行失败: {exc}") from exc

    def _to_report(self, state: TrackState, target: dict) -> dict:
        """把 TrackState 转成外部报告 dict。"""
        return {
            "run_id": state.get("run_id"),
            "status": state.get("status", "unresolved"),
            "target": {
                "type": target.get("type"),
                "ref": target.get("ref"),
            },
            "summary": state.get("summary", ""),
            "timeline": state.get("timeline", []),
            "blockers": state.get("blockers", []),
            "next_actions": state.get("next_actions", []),
            "tool_call_history": state.get("tool_call_history", []),
            "steps": state.get("steps", 0),
        }
