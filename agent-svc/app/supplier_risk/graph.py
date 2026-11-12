"""供应商风险复核 ReAct 子图（think → act → synthesize → self_check）。"""

from __future__ import annotations

import json

from langgraph.graph import StateGraph, END

from app.config import settings
from app.supplier_risk.state import SupplierRiskState
from app.supplier_risk.tools import SupplierRiskTools, tools_prompt

REPORT_SCHEMA_NOTE = """{
  "finding": "一句话结论，必须包含及时率/逾期/价差/发票中的关键数字",
  "evidence": [{"type": "query|policy|case|event", "ref": "单号或条款编号", "note": "说明了什么"}],
  "hypotheses": [{"cause": "可能原因", "confidence": 0.0}],
  "suggested_action": "建议动作，必须引用 POL-SUP-001/POL-PUR-001 的具体条款",
  "visible_to_roles": ["buyer", "purchase_manager", "finance"]
}"""

MAX_SYNTH_RETRIES = 1


def build_graph(llm, tools: SupplierRiskTools, skill_md: str):
    def think(state: SupplierRiskState) -> SupplierRiskState:
        steps = state.get("steps", 0)
        assessment = state.get("assessment") or {}
        if steps == 0:
            state["observations"] = [
                f"确定性判定: {assessment.get('finding')}\n"
                f"风险分: {assessment.get('score')}，等级: {assessment.get('level')}\n"
                f"原因: {'；'.join(assessment.get('reasons') or [])}",
                f"供应商指标: {json.dumps(state.get('metrics') or {}, ensure_ascii=False, default=str)}",
            ]
        history = "\n".join(
            f"[{i + 1}] {item}" for i, item in enumerate(state.get("observations", [])))
        prompt = (
            f"{skill_md}\n\n{tools_prompt()}\n\n"
            f"供应商: {state.get('supplier_code')}，周期: {state.get('period_days')} 天\n"
            f"已获取信息:\n{history}\n\n"
            "决定下一步。信息足够时返回 finish。只输出 JSON：\n"
            '{"tool": "工具名或finish", "args": {...}, "reason": "为什么"}')
        reply = llm.complete(prompt)
        state["steps"] = steps + 1
        try:
            state["action"] = json.loads(reply)
        except Exception:
            state["action"] = {"tool": "finish", "args": {},
                               "reason": "unparseable reply"}
        return state

    def act(state: SupplierRiskState) -> SupplierRiskState:
        action = state.get("action") or {}
        tool = str(action.get("tool", "finish"))
        args = dict(action.get("args") or {})
        # 模型可能输出 camelCase 参数名，统一映射到工具签名。
        if "topK" in args and "top_k" not in args:
            args["top_k"] = args.pop("topK")
        if tool == "finish":
            return state
        run_id = str(state.get("run_id"))
        method = {
            "get_supplier_profile": tools.get_supplier_profile,
            "get_delivery_samples": tools.get_delivery_samples,
            "get_price_samples": tools.get_price_samples,
            "get_invoice_samples": tools.get_invoice_samples,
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

    def synthesize(state: SupplierRiskState) -> SupplierRiskState:
        assessment = state.get("assessment") or {}
        evidence_pool = "\n".join(state.get("observations", []))
        prompt = (
            f"{skill_md}\n\n供应商风险事实:\n{assessment.get('finding')}\n\n"
            f"指标与调查信息:\n{evidence_pool}\n\n"
            f"按以下 JSON 结构输出风险复核报告（只输出 JSON，不要多余文字）:\n"
            f"{REPORT_SCHEMA_NOTE}")
        report = None
        for _ in range(MAX_SYNTH_RETRIES + 1):
            try:
                report = json.loads(llm.complete(prompt))
                if isinstance(report, dict) and report.get("finding"):
                    break
            except Exception:
                report = None
        state["report"] = report
        return state

    def self_check(state: SupplierRiskState) -> SupplierRiskState:
        report = state.get("report") or {}
        errors: list[str] = []
        if not report.get("finding"):
            errors.append("finding missing")
        if not report.get("evidence"):
            errors.append("evidence empty")
        hyps = report.get("hypotheses") or []
        if not 1 <= len(hyps) <= 3:
            errors.append("hypotheses count invalid")
        for item in hyps:
            conf = item.get("confidence")
            if not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
                errors.append("confidence out of range")
                break
        action = str(report.get("suggested_action") or "")
        if "POL-" not in action:
            errors.append("suggested_action missing policy citation")
        state["check_errors"] = errors
        return state

    def route_after_act(state: SupplierRiskState) -> str:
        if (state.get("action") or {}).get("tool") == "finish":
            return "synthesize"
        if state.get("steps", 0) >= settings.supplier_risk_max_steps:
            return "synthesize"
        return "think"

    graph = StateGraph(SupplierRiskState)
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
