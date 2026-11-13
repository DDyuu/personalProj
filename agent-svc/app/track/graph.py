"""追踪 LangGraph 子图。think → plan → act（支持并行）→ synthesize。

节点显式定义，不使用 create_react_agent。LLM 交互统一走 complete(prompt) → JSON。

Graph 不负责歧义判定——那是 TrackService 启动图之前的职责。
Graph 的 think 只消费 state 里已有的 target/candidates，做 LLM 理解确认。
"""

from __future__ import annotations

import json
import time

from langgraph.graph import StateGraph, END

from app.llm.client import strip_fence
from app.track.send_utils import parallel_call
from app.track.state import TrackState
from app.track.tools import TrackTools


def parse_llm_json(raw: str) -> dict:
    """容错解析模型 JSON：去代码围栏，必要时截取首尾大括号。"""
    text = strip_fence(str(raw or "")).strip()
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except Exception:
        start, end = text.find("{"), text.rfind("}")
        if 0 <= start < end:
            try:
                value = json.loads(text[start:end + 1])
                return value if isinstance(value, dict) else {}
            except Exception:
                return {}
        return {}

TRACK_TOOL_WHITELIST = [
    "query_semantic", "get_purchase_order", "get_grn",
    "get_inventory_batches", "get_stock_movement", "match_material",
]

TOOLS_PROMPT = """可用工具（白名单）：
- query_semantic(view, filters, columns, limit): 受限 sem.v_* 视图查询；
  view 必须取自下面的视图清单（不带 sem. 前缀），
  filters 为 [{"column": 列, "op": "=", "value": 值}]
- get_purchase_order(po_no): 查采购订单
- get_grn(grn_no): 查收货单
- get_inventory_batches(material_code): 查库存批次
- get_stock_movement(material_code, days=30): 查最近 N 天出入库
- match_material(keyword, po_no=None): 模糊匹配物料

可用视图：
- v_purchase_order：po_no、supplier_name、order_date、expected_date、status、total_amount
- v_purchase_order_line：po_no、line_no、material_code、material_name、qty、received_qty、open_qty、unit_price、status
- v_receipt：grn_no、po_no、supplier_name、receipt_date、warehouse_name、status、received_qty
- v_inventory_batch：material_code、material_name、warehouse_name、qty_on_hand、age_days、amount
- v_stock_movement：material_code、warehouse_code、move_type、qty、occurred_at
- v_supplier_perf：supplier_name、on_time_rate、po_count、total_amount"""

REPORT_SCHEMA_NOTE = """{
  "status": "traced|partial|unresolved",
  "timeline": [{"time": "时间或步骤编号", "event": "发生了什么", "source": "数据来源"}],
  "blockers": [{"step": "阻断步骤/环节", "detail": "具体原因"}],
  "next_actions": ["建议 1", "建议 2"],
  "summary": "一句话汇总追踪结论"
}"""

MAX_SYNTH_RETRIES = 1


def _tool_method_map(tools: TrackTools) -> dict[str, callable]:
    return {
        "query_semantic": tools.query_semantic,
        "get_purchase_order": tools.get_purchase_order,
        "get_grn": tools.get_grn,
        "get_inventory_batches": tools.get_inventory_batches,
        "get_stock_movement": tools.get_stock_movement,
        "match_material": tools.match_material,
    }


def build_graph(llm, tools: TrackTools, max_steps: int = 10):
    """构建追踪子图并 compile()。

    Args:
        llm: 带 complete(prompt) -> str 的 LLM 客户端。
        tools: TrackTools 实例。
        max_steps: 最大步数，超过强制 synthesize。
    """
    tool_map = _tool_method_map(tools)

    def _run_id(state: TrackState) -> str:
        return str(state.get("run_id") or "graph-local")

    def think(state: TrackState) -> TrackState:
        run_id = _run_id(state)
        intent = state.get("intent", "")
        target = state.get("target") or {}
        history = "\n".join(state.get("observations", []))
        prompt = (
            f"你是 ERP 业务追踪助手。\n\n"
            f"用户意图: {intent}\n"
            f"已知 target: {json.dumps(target, ensure_ascii=False)}\n\n"
            f"已获取信息:\n{history or '(尚无)'}\n\n"
            f"判断意图是否明确、target 是否有效。如果 target 已有 ambiguous=True "
            f"或 candidates 非空，就输出 ambiguous 动作。\n\n"
            f"只输出 JSON：\n"
            f'{{"intent_understood": "...", '
            f'"target": {{"type": "po|grn|material", "ref": "..."}}, '
            f'"action": {{"type": "confirm"|"ambiguous"}}}}'
        )
        reply = llm.complete(prompt)
        parsed = parse_llm_json(reply)
        if not parsed:
            parsed = {"intent_understood": intent,
                      "target": target or {},
                      "action": {"type": "confirm"}}

        llm_target = parsed.get("target") or {}
        merged_target = dict(target) if isinstance(target, dict) else {}
        if llm_target:
            merged_target.update(llm_target)
        state["target"] = merged_target

        # state 里如果已有的 candidates/ambiguous 标志优先——TrackService 在启动图前判断
        if merged_target.get("ambiguous") or merged_target.get("candidates"):
            state["status"] = "ambiguous"
            state["action"] = {"type": "ambiguous"}
        else:
            state["action"] = {"type": "thinked", "parsed": parsed}

        state["steps"] = state.get("steps", 0)
        return state

    def plan(state: TrackState) -> TrackState:
        run_id = _run_id(state)
        target = state.get("target") or {}
        history = "\n".join(state.get("observations", []))
        tool_history = json.dumps(state.get("tool_call_history", []),
                                  ensure_ascii=False, default=str)
        prompt = (
            f"{TOOLS_PROMPT}\n\n"
            f"用户意图: {state.get('intent', '')}\n"
            f"目标: {json.dumps(target, ensure_ascii=False)}\n\n"
            f"已获取信息:\n{history or '(尚无)'}\n\n"
            f"历史工具调用:\n{tool_history or '(尚无)'}\n\n"
            f"决定下一步要调哪些工具（可并行多个互不依赖的）。"
            f"信息已足够回答时 tool_calls 输出空数组，finish_reason 填 'done'。\n\n"
            f"只输出 JSON：\n"
            f'{{"tool_calls": [{{"tool": "工具名", "args": {{...}}, "reason": "..."}}, ...], '
            f'"finish_reason": "done|partial|unresolved|..."}}'
        )
        reply = llm.complete(prompt)
        parsed = parse_llm_json(reply)
        if not parsed:
            parsed = {"tool_calls": [], "finish_reason": "parse_error"}

        tool_calls = parsed.get("tool_calls") or []
        # 工具名白名单过滤——未知工具静默丢弃
        clean_calls = [c for c in tool_calls
                       if isinstance(c, dict) and c.get("tool") in TRACK_TOOL_WHITELIST]

        state["action"] = {"tool_calls": clean_calls,
                           "finish_reason": parsed.get("finish_reason")}
        state["steps"] = state.get("steps", 0) + 1
        return state

    def act(state: TrackState) -> TrackState:
        run_id = _run_id(state)
        action = state.get("action") or {}
        calls = action.get("tool_calls") or []
        if not calls:
            return state

        # 组装并行调用项
        items: list[dict] = []
        for c in calls:
            tool_name = c.get("tool", "")
            args = c.get("args") or {}
            method = tool_map.get(tool_name)
            if method is None:
                # 未知工具：直接记失败，不进入线程池
                started = time.monotonic()
                _record(state, step=state["steps"], tool=tool_name, args=args,
                        ok=False, result={"error": f"unknown tool: {tool_name}"},
                        duration_ms=int((time.monotonic() - started) * 1000))
                continue
            # TrackTools 方法签名：(run_id, **args)
            items.append({
                "name": tool_name,
                "tool": method,
                "args": {"run_id": run_id, **args},
            })

        if not items:
            return state

        results = parallel_call(items, timeout_each=15.0)
        for r, c in zip(results, calls):
            tool_name = r.get("tool") or c.get("tool", "")
            args = c.get("args") or {}
            ok = bool(r.get("ok"))
            result_data = r.get("result") if ok else {"error": r.get("error", "unknown")}
            _record(state, step=state["steps"], tool=tool_name, args=args,
                    ok=ok, result=result_data,
                    duration_ms=r.get("duration_ms", 0))
        return state

    def synthesize(state: TrackState) -> TrackState:
        target = state.get("target") or {}

        # 歧义状态：不调 LLM，直接出 ambiguous 报告
        if state.get("status") == "ambiguous":
            state["timeline"] = []
            state["blockers"] = [{"step": "歧义澄清",
                                  "detail": "存在多个候选目标，需用户选择后再追踪"}]
            state["next_actions"] = [
                "让用户从候选列表中明确选择具体的 PO/GRN/物料编号"]
            state["summary"] = f"目标 {json.dumps(target, ensure_ascii=False)} 标识不唯一"
            return state

        observations = "\n".join(state.get("observations", []))
        tool_history = json.dumps(state.get("tool_call_history", []),
                                  ensure_ascii=False, default=str)
        prompt = (
            f"你是 ERP 业务追踪助手。\n\n"
            f"用户意图: {state.get('intent', '')}\n"
            f"目标: {json.dumps(target, ensure_ascii=False)}\n"
            f"执行步数: {state.get('steps', 0)}\n\n"
            f"追踪过程中获取的全部信息:\n{observations or '(无)'}\n\n"
            f"工具调用流水:\n{tool_history or '(无)'}\n\n"
            f"按以下 JSON 结构输出追踪报告（只输出 JSON，不要多余文字）:\n"
            f"{REPORT_SCHEMA_NOTE}\n\n"
            f"信息不完整时 status 选 partial；始终 unresolved 选 unresolved。"
        )

        report = None
        for _ in range(MAX_SYNTH_RETRIES + 1):
            try:
                report = parse_llm_json(llm.complete(prompt))
                if report and "summary" in report:
                    break
            except Exception:
                report = None

        if not report:
            report = {
                "status": "partial",
                "timeline": [],
                "blockers": [{"step": "synthesize_failed",
                              "detail": "报告生成失败，返回已有信息"}],
                "next_actions": ["重试追踪或人工复核"],
                "summary": "追踪报告生成失败，请查看 tool_call_history",
            }

        state["status"] = report.get("status", "partial")
        state["timeline"] = report.get("timeline") or []
        state["blockers"] = report.get("blockers") or []
        state["next_actions"] = report.get("next_actions") or []
        state["summary"] = report.get("summary", "")
        return state

    def _record(state: TrackState, *, step: int, tool: str, args: dict,
                ok: bool, result: dict, duration_ms: int) -> None:
        state.setdefault("tool_call_history", []).append({
            "step": step,
            "tool": tool,
            "args": args,
            "ok": ok,
            "result": result if isinstance(result, dict) else {"value": str(result)[:500]},
            "duration_ms": duration_ms,
        })
        summary = json.dumps(result, ensure_ascii=False, default=str)
        state.setdefault("observations", []).append(
            f"[step {step}] {tool}({'ok' if ok else 'FAIL'}) → {summary[:600]}")

    # ---------- 路由 ----------

    def route_after_think(state: TrackState) -> str:
        if state.get("status") == "ambiguous":
            return "synthesize"
        # 如果 state 从 TrackService 带来 ambiguous 标志
        target = state.get("target") or {}
        if isinstance(target, dict) and (target.get("ambiguous") or target.get("candidates")):
            state["status"] = "ambiguous"
            return "synthesize"
        return "plan"

    def route_after_plan(state: TrackState) -> str:
        action = state.get("action") or {}
        calls = action.get("tool_calls") or []
        if not calls:
            return "synthesize"
        return "act"

    def route_after_act(state: TrackState) -> str:
        if state.get("steps", 0) >= max_steps:
            return "synthesize"
        return "think"

    graph = StateGraph(TrackState)
    graph.add_node("think", think)
    graph.add_node("plan", plan)
    graph.add_node("act", act)
    graph.add_node("synthesize", synthesize)
    graph.set_entry_point("think")
    graph.add_conditional_edges("think", route_after_think,
                                {"plan": "plan", "synthesize": "synthesize"})
    graph.add_conditional_edges("plan", route_after_plan,
                                {"act": "act", "synthesize": "synthesize"})
    graph.add_conditional_edges("act", route_after_act,
                                {"think": "think", "synthesize": "synthesize"})
    graph.add_edge("synthesize", END)
    return graph.compile()
