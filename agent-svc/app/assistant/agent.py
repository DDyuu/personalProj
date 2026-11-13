"""对话式采购助手：LangGraph ReAct Agent 负责选工具与判断结束。

执行层仍然是项目的只读工具：语义视图、权限注入、审计都在工具内部完成。
超时用线程池兜底；工具入口检查 deadline，避免超时后继续打数据库。
"""

from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime
from typing import Any, AsyncIterator
from zoneinfo import ZoneInfo

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.prebuilt import create_react_agent

from app.assistant.context import AssistantContext, as_dict
from app.assistant.model import OpenAICompatibleChatModel
from app.assistant.tools import AssistantDeps, build_deps, build_tools
from app.audit.client import AuditClient
from app.config import settings
from app.mcp.principal import Principal

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是 ERP 采购助手，服务采购员与管理员，只负责只读查询与分析。

工作规则：
1. 先调用工具获取事实，禁止编造单号、数量、日期和供应商。
2. 回答必须基于工具返回结果；数据不足时明确说明缺少什么，不要猜测。
3. 涉及制度、审批权限、处置建议时，先调用 search_policy，并在回答中引用
   doc_code 与 section；没有检索到条款就说没有找到，不要虚构条款。
4. 不输出 SQL，用业务语言给结论，必要时列出关键数据。
5. 不能执行任何写操作；发现需要写操作时，提示用户走对应的业务页面。

可用语义视图（query_semantic 的 view 参数，不带 sem. 前缀）：
- v_purchase_order：采购订单头（供应商、下单日期、预计到货 expected_date、状态）
- v_purchase_order_line：采购订单行（物料、采购数量 qty、已收 received_qty、未收 open_qty）
- v_receipt：收货单（收货日期 receipt_date、仓库、收货数量与金额）
- v_inventory_batch：在库批次（物料、仓库、在库数量、库龄、库存金额）
- v_stock_movement：库存流水（出入库类型、数量、发生时间）
- v_inventory_turnover：按月物料库存周转率
- v_material_slow_moving：呆滞物料（呆滞天数 days_since_last_out）
- v_supplier_perf：供应商表现（交付及时率 on_time_rate、采购单数、采购金额）
- v_ap_invoice：应付发票头
- v_ap_accrual：应付暂估

按单号查询优先用 get_purchase_order / get_grn；库存动作用
get_inventory_batches / get_stock_movement；物料名称不确定时先 match_material。
供应商及时率、排名类问题直接用 v_supplier_perf 的 on_time_rate，不要自己拼收货日期。"""


def _today() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")


def _system_prompt() -> str:
    """在基础提示词上补运行时事实，避免模型声称缺少日期基准。"""
    return (
        f"{SYSTEM_PROMPT}\n\n"
        f"当前日期：{_today()}（Asia/Shanghai）。\n"
        "涉及逾期、超期、最近 N 天、今年、上个月等相对时间时，一律以该日期为今天，"
        "不要声称缺少当前日期基准。\n"
        "工具返回 truncated=true 时：returned_rows 是本次实际返回行数，不能当作总数；"
        "需要精确条数时调用 count_semantic；问“多少种/多少个不同”时用 "
        "distinct_by 做去重计数。\n"
        "不确定视图里有哪些列时先调用 describe_view，不要猜字段名。\n"
        "最终回答必须遵守：\n"
        "1. 先给结论，再列关键数据或依据；不要在正文里输出原始 SQL。\n"
        "2. 禁止复述“我先查询…又查询…结果被截断…我还需要再查”这类执行过程，"
        "工具调用过程对用户不可见。\n"
        "3. 数据不完整时，直接给出已确认的结论与前 N 条，并补一句"
        "“仅基于当前筛选范围的前 N 条”；不要停在中间状态、只描述下一步计划。\n"
        "4. 确实无法回答时，明确说明缺少哪个条件（时间范围、单号或供应商），"
        "并给出一个可以直接重试的问法。\n"
        "常见问题配方：\n"
        "- 逾期/超期/未到货风险：\n"
        "  1) query_semantic v_purchase_order_line，filters open_qty > 0，"
        "columns [po_no, material_code, open_qty]，limit 50；\n"
        "  2) query_semantic v_purchase_order，filters status = 'APPROVED' 且 "
        "expected_date < 今天，columns [po_no, supplier_name, expected_date, status]，"
        "limit 50；\n"
        "  3) 取两者 po_no 的交集，按 expected_date 升序，最多列 10 条；"
        "交集总数用 count_semantic 统计。\n"
        "- “最近”没有明确范围时，默认按近 30 天理解，并在回答里说明这个口径。"
    )


def _content(message: BaseMessage) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "".join(parts)
    return str(content)


def _history_messages(history: list[dict] | None, turns: int,
                      max_chars: int) -> list[BaseMessage]:
    items = list(history or [])[-(turns * 2):]
    messages: list[BaseMessage] = []
    for item in items:
        role = item.get("role") if isinstance(item, dict) else ""
        content = item.get("content") if isinstance(item, dict) else ""
        if role not in ("user", "assistant") or not content:
            continue
        text = str(content)[:1000]
        messages.append(HumanMessage(content=text) if role == "user"
                        else AIMessage(content=text))
    while len(messages) > 1 and sum(len(_content(m)) for m in messages) > max_chars:
        messages.pop(0)
    return messages


def _last_answer(messages: list[BaseMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, AIMessage) and not message.tool_calls:
            text = _content(message).strip()
            if text:
                return text
    return ""


def run_assistant(question: str, history: list[dict] | None,
                  principal: Principal, roles: list[str], run_id: str,
                  model: OpenAICompatibleChatModel | None,
                  deps: AssistantDeps | None = None,
                  audit: AuditClient | None = None,
                  timeout: float | None = None) -> dict[str, Any]:
    timeout = float(timeout or settings.assistant_total_timeout)
    ctx = AssistantContext(
        principal=principal,
        run_id=run_id,
        audit=audit or AuditClient(settings.erp_base_url, settings.erp_internal_token),
        deadline=time.monotonic() + timeout,
    )
    deps = deps or build_deps(principal, run_id)
    tools = build_tools(ctx, deps, roles)

    if model is None:
        return {"run_id": run_id, "answer": "", "citations": [],
                "tool_calls": [], "status": "error",
                "error": "未配置模型，无法使用采购助手"}

    agent = create_react_agent(
        model, tools,
        prompt=SystemMessage(content=_system_prompt()),
        version="v2",
    )
    messages = _history_messages(
        history, settings.assistant_history_turns,
        settings.assistant_history_max_chars) + [HumanMessage(content=question)]
    # ReAct 一轮通常包含 agent + tools 两次状态迁移；给足工具轮次，
    # 避免宽泛问题因为并行工具调用很快撞到递归上限。
    config = {"recursion_limit": max(25, settings.assistant_max_steps * 4 + 1)}

    status = "ok"
    error: str | None = None
    partial = False
    result: dict[str, Any] = {}
    # 不用 with：超时后不能等线程结束，否则整体超时形同虚设。
    # 工具入口会检查 deadline，避免后台线程继续打数据库。
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(agent.invoke, {"messages": messages}, config)
    try:
        result = future.result(timeout=timeout)
    except FutureTimeout:
        status = "timeout"
        error = "助手响应超时，请缩小问题范围后重试"
    except Exception as exc:  # noqa: BLE001
        if type(exc).__name__ == "GraphRecursionError":
            status = "partial"
            partial = True
        else:
            status = "error"
            error = f"{type(exc).__name__}: {exc}"
    finally:
        pool.shutdown(wait=False)

    answer = _last_answer(result.get("messages") or []) if status == "ok" else ""
    if partial:
        answer = (
            "查询步骤已达到上限，已获取部分数据但未能生成完整结论。"
            "请缩小问题范围（例如指定采购单号、时间范围或供应商）后重试。"
        )
    return {
        "run_id": run_id,
        "answer": answer,
        "citations": [
            {"type": c.type, "ref": c.ref, "note": c.note, "content": c.content}
            for c in ctx.citations[:6]
        ],
        "tool_calls": [as_dict(record) for record in ctx.records],
        "status": status,
        "error": (error or "")[:300] or None,
    }


async def stream_assistant(question: str, history: list[dict] | None,
                           principal: Principal, roles: list[str], run_id: str,
                           model: OpenAICompatibleChatModel | None,
                           deps: AssistantDeps | None = None,
                           audit: AuditClient | None = None,
                           timeout: float | None = None) -> AsyncIterator[dict]:
    """流式版本的助手：token、工具状态、最终元数据都通过事件返回。"""
    timeout = float(timeout or settings.assistant_total_timeout)
    ctx = AssistantContext(
        principal=principal,
        run_id=run_id,
        audit=audit or AuditClient(settings.erp_base_url, settings.erp_internal_token),
        deadline=time.monotonic() + timeout,
    )
    deps = deps or build_deps(principal, run_id)
    tools = build_tools(ctx, deps, roles)

    if model is None:
        yield {"event": "done", "data": {
            "run_id": run_id, "status": "error",
            "error": "未配置模型，无法使用采购助手",
            "citations": [], "tool_calls": [], "duration_ms": 0}}
        return

    agent = create_react_agent(
        model, tools,
        prompt=SystemMessage(content=_system_prompt()),
        version="v2",
    )
    messages = _history_messages(
        history, settings.assistant_history_turns,
        settings.assistant_history_max_chars) + [HumanMessage(content=question)]
    config = {"recursion_limit": max(25, settings.assistant_max_steps * 4 + 1)}

    status = "ok"
    error: str | None = None
    started = time.monotonic()
    answer_parts: list[str] = []
    try:
        async with asyncio.timeout(timeout):
            async for event in agent.astream_events(
                    {"messages": messages}, config, version="v2"):
                kind = event.get("event")
                if kind == "on_chat_model_stream":
                    chunk = (event.get("data") or {}).get("chunk")
                    text = _content(chunk) if chunk is not None else ""
                    if text:
                        answer_parts.append(text)
                        yield {"event": "token", "data": {"text": text}}
                elif kind == "on_tool_start":
                    yield {"event": "tool", "data": {
                        "name": event.get("name") or "", "status": "start"}}
                elif kind == "on_tool_end":
                    yield {"event": "tool", "data": {
                        "name": event.get("name") or "", "status": "end"}}
    except TimeoutError:
        status = "timeout"
        error = "助手响应超时，请缩小问题范围后重试"
    except Exception as exc:  # noqa: BLE001
        if type(exc).__name__ == "GraphRecursionError":
            status = "partial"
            yield {"event": "token", "data": {
                "text": "查询步骤已达到上限，已获取部分数据但未能生成完整结论。"
                        "请缩小问题范围（例如指定采购单号、时间范围或供应商）后重试。"}}
        else:
            status = "error"
            error = f"{type(exc).__name__}: {exc}"

    yield {"event": "done", "data": {
        "run_id": run_id,
        "status": status,
        "error": (error or "")[:300] or None,
        "answer": "".join(answer_parts),
        "citations": [
            {"type": c.type, "ref": c.ref, "note": c.note, "content": c.content}
            for c in ctx.citations[:6]
        ],
        "tool_calls": [as_dict(record) for record in ctx.records],
        "duration_ms": int((time.monotonic() - started) * 1000),
    }}
