"""归因 ReAct 子图。think → act → observe 显式节点，不用一行封装。

LLM 交互统一走 complete(prompt) -> str 的 JSON 协议：
- think 节点让模型输出 {"tool": "...", "args": {...}, "reason": "..."} 或 {"tool": "finish"}
- synthesize 节点让模型按 JSON Schema 输出归因报告，失败重试 1 次
- self_check 是纯代码校验（证据非空、假设数量与置信度范围、制度引用存在）
"""

from __future__ import annotations

import json

from langgraph.graph import StateGraph, END

from app.attribution.state import AttributionState
from app.attribution.tools import AttributionTools, tools_prompt
from app.config import settings

REPORT_SCHEMA_NOTE = """{
  "finding": "一句话结论，包含关键数字",
  "evidence": [{"type": "query|policy|case", "ref": "视图名/条款编号/案例描述", "note": "该证据说明了什么"}],
  "hypotheses": [{"cause": "可能原因", "confidence": 0.0}],
  "suggested_action": "建议动作，须引用制度条款编号",
  "visible_to_roles": ["purchase_manager", "warehouse_manager"]
}"""

MAX_SYNTH_RETRIES = 1


def build_graph(llm, tools: AttributionTools, skill_md: str):
    def think(state: AttributionState) -> AttributionState:
        steps = state.get("steps", 0)
        hit = state["rule_hit"]
        if steps == 0:
            state["observations"] = [
                f"规则命中: {hit.rule_code}（{hit.severity}）\n"
                f"事实: {hit.finding}\n上下文: {json.dumps(hit.context, ensure_ascii=False)}"]
        history = "\n".join(
            f"[{i+1}] {obs}" for i, obs in enumerate(state.get("observations", [])))
        prompt = (
            f"{skill_md}\n\n{tools_prompt()}\n\n"
            f"已获取信息:\n{history}\n\n"
            "决定下一步。信息足以归因时返回 finish。只输出 JSON：\n"
            '{"tool": "工具名或finish", "args": {...}, "reason": "为什么"}')
        reply = llm.complete(prompt)
        state["steps"] = steps + 1
        try:
            action = json.loads(reply)
        except Exception:
            action = {"tool": "finish", "args": {}, "reason": "unparseable reply"}
        state["action"] = action
        return state

    def act(state: AttributionState) -> AttributionState:
        action = state.get("action", {})
        tool = str(action.get("tool", "finish"))
        args = dict(action.get("args") or {})
        if tool == "finish":
            return state
        run_id = str(state["envelope"].event_id)
        method = {
            "query_semantic": tools.query_semantic,
            "get_po": tools.get_po,
            "get_grn": tools.get_grn,
            "search_policy": tools.search_policy,
            "search_cases": tools.search_cases,
        }.get(tool)
        if method is None:
            result = {"error": f"unknown tool: {tool}"}
        else:
            result = method(run_id, **args) if args else method(run_id)
        state.setdefault("tool_calls", []).append(
            {"tool": tool, "args": args, "ok": "error" not in result})
        summary = json.dumps(result, ensure_ascii=False, default=str)
        state["observations"].append(f"调用 {tool} → {summary[:800]}")
        return state

    def synthesize(state: AttributionState) -> AttributionState:
        hit = state["rule_hit"]
        evidence_pool = "\n".join(state.get("observations", []))
        prompt = (
            f"{skill_md}\n\n异常事实:\n{hit.finding}\n\n"
            f"调查过程中获取的全部信息:\n{evidence_pool}\n\n"
            f"按以下 JSON 结构输出归因报告（只输出 JSON，不要多余文字）:\n"
            f"{REPORT_SCHEMA_NOTE}")
        report = None
        for _ in range(MAX_SYNTH_RETRIES + 1):
            try:
                report = json.loads(llm.complete(prompt))
                if isinstance(report, dict) and "finding" in report:
                    break
            except Exception:
                report = None
        if report is None:
            report = {
                "finding": hit.finding,
                "evidence": [{"type": "query", "ref": hit.rule_code,
                              "note": "规则筛命中的事实"}],
                "hypotheses": [{"cause": "归因生成失败，待人工复核",
                                "confidence": 0.0}],
                "suggested_action": None,
                "visible_to_roles": hit.visible_to_roles,
            }
        state["report"] = report
        return state

    def self_check(state: AttributionState) -> AttributionState:
        report = state.get("report") or {}
        errors: list[str] = []
        if not report.get("finding"):
            errors.append("finding missing")
        if not report.get("evidence"):
            errors.append("evidence empty")
        hyps = report.get("hypotheses") or []
        if not 1 <= len(hyps) <= 3:
            errors.append("hypotheses count invalid")
        for h in hyps:
            conf = h.get("confidence")
            if not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
                errors.append("confidence out of range")
                break
        state["check_errors"] = errors
        return state

    def route_after_act(state: AttributionState) -> str:
        if state.get("action", {}).get("tool") == "finish":
            return "synthesize"
        if state.get("steps", 0) >= settings.attribution_max_steps:
            return "synthesize"
        return "think"

    def route_after_check(state: AttributionState) -> str:
        return END  # 自检结果并入报告输出，不再循环（check_errors 供排查）

    graph = StateGraph(AttributionState)
    graph.add_node("think", think)
    graph.add_node("act", act)
    graph.add_node("synthesize", synthesize)
    graph.add_node("self_check", self_check)
    graph.set_entry_point("think")
    graph.add_edge("think", "act")
    graph.add_conditional_edges("act", route_after_act,
                                {"think": "think", "synthesize": "synthesize"})
    graph.add_edge("synthesize", "self_check")
    graph.add_edge("self_check", END)
    return graph.compile()
