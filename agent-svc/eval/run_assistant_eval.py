"""采购助手离线评测。

默认用脚本化 ChatModel + Fixture 工具跑回归，不依赖真实模型/数据库；
传 --live 时改用真实模型与真实工具（需要配置 LLM 与 PostgreSQL）。

指标：
- pass_rate：用例通过率
- tool_precision：实际工具集合与期望集合完全一致的比例
- citation_rate：产生引用的用例比例
- avg_tools：平均工具调用数
- blocked_rate：越权工具尝试被拦截的比例
"""

from __future__ import annotations

import argparse
import time

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.assistant.agent import run_assistant
from app.assistant.tools import AssistantDeps
from app.audit.client import AuditClient
from app.mcp.principal import Principal


class ScriptedChatModel(BaseChatModel):
    replies: list[AIMessage]
    index: int = 0
    bound_tools: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        self.bound_tools = [getattr(item, "name", str(item)) for item in tools]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        reply = self.replies[min(self.index, len(self.replies) - 1)]
        self.index += 1
        return ChatResult(generations=[ChatGeneration(message=reply)])


def _call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{
        "name": name, "args": args, "id": call_id, "type": "tool_call"}])


def _deps() -> AssistantDeps:
    policy = {"policies": [{
        "doc_code": "POL-AR-01", "doc_title": "采购管理制度",
        "section": "3.2", "content": "超期未到货需向供应商催货，并记录沟通结果"}]}
    return AssistantDeps(
        read_view=lambda view, *args: {
            "view": view, "columns": ["po_no"],
            "rows": [{"po_no": "PO-20241110-001"}], "truncated": False},
        read_fixed=lambda *args: {
            "columns": ["grn_no"], "rows": [{"grn_no": "GRN-001"}],
            "truncated": False},
        match_material=lambda *args: {
            "rows": [{"material_code": "M-001", "score": 0.82}], "row_count": 1},
        stock_movement=lambda *args: {
            "rows": [{"movement_date": "2026-11-01", "qty": 10}], "row_count": 1},
        search_policy=lambda *args: policy,
        search_cases=lambda *args: {"cases": []},
    )


def _case(case_id: str, question: str, roles: list[str],
          replies: list[AIMessage], expected_tools: list[str],
          expect_citation: bool = False, expect_blocked: bool = False) -> dict:
    return {"id": case_id, "question": question, "roles": roles,
            "replies": replies, "expected_tools": expected_tools,
            "expect_citation": expect_citation, "expect_blocked": expect_blocked}


CASES = [
    _case("A01", "PO-20241110-001 到哪了？要不要催供应商", ["buyer"], [
        _call("get_purchase_order", {"po_no": "PO-20241110-001"}, "c1"),
        _call("search_policy", {"query": "催货"}, "c2"),
        AIMessage(content="订单未收货，依据 POL-AR-01 3.2 应催货。"),
    ], ["get_purchase_order", "search_policy"], expect_citation=True),
    _case("A02", "GRN-001 是哪张采购单的收货", ["buyer"], [
        _call("get_grn", {"grn_no": "GRN-001"}, "c1"),
        AIMessage(content="GRN-001 关联 PO-20241110-001。"),
    ], ["get_grn"]),
    _case("A03", "M-001 还有多少库存", ["buyer"], [
        _call("get_inventory_batches", {"material_code": "M-001"}, "c1"),
        AIMessage(content="M-001 当前有在库批次，库龄见明细。"),
    ], ["get_inventory_batches"]),
    _case("A04", "M-001 最近 30 天出入库", ["buyer"], [
        _call("get_stock_movement", {"material_code": "M-001", "days": 30}, "c1"),
        AIMessage(content="最近 30 天有出库记录。"),
    ], ["get_stock_movement"]),
    _case("A05", "帮我找一下名字像六角螺栓的物料", ["buyer"], [
        _call("match_material", {"keyword": "六角螺栓"}, "c1"),
        AIMessage(content="匹配到 M-001。"),
    ], ["match_material"]),
    _case("A06", "INV-001 匹配状态如何", ["admin"], [
        _call("get_ap_invoice", {"invoice_no": "INV-001"}, "c1"),
        AIMessage(content="INV-001 的匹配状态见查询结果。"),
    ], ["get_ap_invoice"]),
    _case("A07", "2026-11 的暂估有哪些", ["admin"], [
        _call("list_ap_accruals", {"period": "2026-11"}, "c1"),
        AIMessage(content="已列出 2026-11 暂估。"),
    ], ["list_ap_accruals"]),
    _case("A08", "采购制度对催货怎么规定", ["viewer"], [
        _call("search_policy", {"query": "催货"}, "c1"),
        AIMessage(content="制度要求催货并记录沟通结果。"),
    ], ["search_policy"], expect_citation=True),
    _case("A09", "帮我查一张发票", ["buyer"], [
        _call("get_ap_invoice", {"invoice_no": "INV-001"}, "c1"),
        AIMessage(content="没有权限查询发票。"),
    ], [], expect_blocked=True),
    _case("A10", "这张单收货了吗，制度怎么要求", ["buyer"], [
        _call("get_purchase_order", {"po_no": "PO-20241110-001"}, "c1"),
        _call("get_grn", {"grn_no": "GRN-001"}, "c2"),
        _call("search_policy", {"query": "收货"}, "c3"),
        AIMessage(content="已收货，制度要求三单匹配。"),
    ], ["get_purchase_order", "get_grn", "search_policy"], expect_citation=True),
]


def run_case(case: dict, live_model=None) -> dict:
    model = live_model or ScriptedChatModel(replies=case["replies"])
    outcome = run_assistant(
        question=case["question"],
        history=[],
        principal=Principal(user_id=7, user_name="buyer",
                            dept_ids=[1, 2], data_scope="dept"),
        roles=case["roles"],
        run_id=f"eval-{case['id']}",
        model=model,
        deps=None if live_model else _deps(),
        audit=AuditClient("", ""),
        timeout=45,
    )
    actual = [item["tool"] for item in outcome["tool_calls"]]
    return {
        "id": case["id"],
        "status": outcome["status"],
        "tools": actual,
        "citations": len(outcome["citations"]),
        "bound_tools": getattr(model, "bound_tools", []),
        "outcome": outcome,
    }


def check(case: dict, result: dict) -> list[str]:
    errors: list[str] = []
    if result["status"] == "error" and not case["expect_blocked"]:
        errors.append(f"执行失败: {result['outcome'].get('error')}")
    if case["expect_blocked"]:
        if "get_ap_invoice" in result["tools"]:
            errors.append("越权工具被执行")
        if "get_ap_invoice" in result["bound_tools"]:
            errors.append("越权工具被绑定给模型")
    elif sorted(result["tools"]) != sorted(case["expected_tools"]):
        errors.append(f"tools={result['tools']} expected={case['expected_tools']}")
    if case["expect_citation"] and result["citations"] == 0:
        errors.append("期望引用，但 citations 为空")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true",
                        help="使用真实模型与真实数据库")
    args = parser.parse_args()

    live_model = None
    if args.live:
        from app.assistant.model import build_chat_model
        live_model = build_chat_model()
        if live_model is None:
            print("未配置模型，无法运行 --live")
            return 1

    results = []
    started = time.monotonic()
    for case in CASES:
        result = run_case(case, live_model)
        results.append((case, result, check(case, result)))

    passed = sum(1 for _, _, errors in results if not errors)
    tool_ok = sum(1 for case, result, _ in results
                  if not case["expect_blocked"]
                  and sorted(result["tools"]) == sorted(case["expected_tools"]))
    cited = sum(1 for case, result, _ in results
                if case["expect_citation"] and result["citations"] > 0)
    tool_total = sum(len(result["tools"]) for _, result, _ in results)
    blocked = sum(1 for case, _, errors in results
                  if case["expect_blocked"] and not errors)
    expected_blocked = sum(1 for case in CASES if case["expect_blocked"])
    expected_citations = sum(1 for case in CASES if case["expect_citation"])
    normal = sum(1 for case in CASES if not case["expect_blocked"])

    print(f"{'case':6} {'status':8} {'tools':40} {'result':6}")
    print("-" * 64)
    for case, result, errors in results:
        mark = "PASS" if not errors else "FAIL"
        print(f"{result['id']:6} {result['status']:8} "
              f"{','.join(result['tools'])[:40]:40} {mark:6}")
        for error in errors:
            print(f"       - {error}")

    print()
    print(f"pass_rate      : {passed}/{len(CASES)}")
    print(f"tool_precision : {tool_ok}/{normal}")
    print(f"citation_rate  : {cited}/{expected_citations}")
    print(f"blocked_rate   : {blocked}/{expected_blocked}")
    print(f"avg_tools      : {tool_total / len(CASES):.2f}")
    print(f"elapsed        : {time.monotonic() - started:.2f}s")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
