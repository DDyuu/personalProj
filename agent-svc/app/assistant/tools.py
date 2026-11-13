"""助手的只读工具集。

工具只负责"把参数翻译成一次受控读取"，SQL 校验、列级裁剪、行级权限
仍由 app.semantic.read 与 TrackTools 完成；每次执行都记到同一轮 run 下。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable

from langchain_core.tools import tool

from app.assistant.context import AssistantContext
from app.config import settings
from app.kb.client import KbClient
from app.semantic.read import count_scoped, describe_view, read_fixed, read_scoped
from app.semantic.scope import ScopeError
from app.track.tools import TrackTools

MAX_ROWS = 200
MAX_CHARS = 12000

ORDER_COLUMNS = ["po_no", "supplier_name", "order_date", "expected_date", "status"]
GRN_COLUMNS = ["grn_no", "po_no", "receipt_date", "warehouse_name", "status"]
BATCH_COLUMNS = ["material_code", "material_name", "qty_on_hand", "age_days"]
AP_INVOICE_COLUMNS = ["invoice_no", "supplier_name", "po_no", "invoice_date", "status_cn"]
AP_ACCRUAL_COLUMNS = ["period", "po_no", "supplier_name", "material_code",
                      "material_name", "qty", "unit_price", "status"]

COMMON_TOOLS = [
    "query_semantic", "count_semantic", "describe_view", "get_purchase_order",
    "get_grn", "get_inventory_batches", "get_stock_movement", "stock_coverage",
    "match_material", "search_policy",
]
ADMIN_TOOLS = COMMON_TOOLS + ["get_ap_invoice", "list_ap_accruals", "search_cases"]


@dataclass
class AssistantDeps:
    read_view: Callable[..., dict]
    read_fixed: Callable[..., dict]
    match_material: Callable[..., dict]
    stock_movement: Callable[..., dict]
    search_policy: Callable[..., dict]
    search_cases: Callable[..., dict]
    stock_coverage: Callable[..., dict] | None = None
    count_view: Callable[..., dict] | None = None
    describe_view: Callable[..., dict] | None = None


def build_deps(principal, run_id: str) -> AssistantDeps:
    """生产依赖：只读账号 + 知识库 MCP。审计由 AssistantContext 统一记。"""
    dept_ids = None if principal.data_scope == "all" else (principal.dept_ids or [])
    track = TrackTools(settings.ro_dsn, audit_client=None, dept_ids=dept_ids)
    kb = KbClient(settings.svc_base_url, settings.erp_internal_token, audit=None,
                  user_id=principal.user_id, mode="interactive")
    return AssistantDeps(
        read_view=lambda view, filters, columns, order_by, limit: read_scoped(
            principal, view, filters, columns, order_by, limit),
        read_fixed=lambda view, columns, filters, limit: read_fixed(
            principal, view, columns, filters, limit),
        count_view=lambda view, filters, distinct_by=None: count_scoped(
            principal, view, filters, distinct_by),
        describe_view=describe_view,
        match_material=lambda keyword, po_no=None: track.match_material(
            "", keyword, po_no),
        stock_movement=lambda material_code, days=30: track.get_stock_movement(
            "", material_code, days),
        stock_coverage=lambda days=90, top_n=8: track.stock_coverage(
            "", days, top_n),
        search_policy=lambda query, top_k=4: kb.call(
            run_id, "search_policy", {"query": query, "top_k": top_k}),
        search_cases=lambda query, top_k=3: kb.call(
            run_id, "search_cases", {"query": query, "top_k": top_k}),
    )


def allowed_tool_names(roles: list[str] | None) -> list[str]:
    role_set = {str(role).lower() for role in (roles or [])}
    if "admin" in role_set:
        return list(ADMIN_TOOLS)
    if "buyer" in role_set:
        return list(COMMON_TOOLS)
    # 未知角色默认最小权限：只允许查制度
    return ["search_policy"]


def _dump(result: Any) -> str:
    """工具输出统一入口：永远返回合法 JSON。

    结果超过字符预算时按行收缩，并在 JSON 内标记 truncated / returned_rows，
    绝不把 JSON 文本从中间截断——半截 JSON 会让模型无法解析，只能复述“结果被截断”。
    """
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) <= MAX_CHARS:
        return text

    if not isinstance(result, dict):
        return json.dumps({"truncated": True,
                           "message": "结果过大，已省略；请缩小查询范围"},
                          ensure_ascii=False)

    trimmed = dict(result)
    rows = trimmed.get("rows")
    if isinstance(rows, list) and rows:
        kept = list(rows)
        while kept:
            kept = kept[:max(1, len(kept) // 2)]
            candidate = dict(trimmed)
            candidate["rows"] = kept
            candidate["truncated"] = True
            candidate["returned_rows"] = len(kept)
            candidate["message"] = (
                "结果过大，仅返回部分行；不要用返回行数当总数，"
                "需要精确条数请调用 count_semantic，或增加筛选条件")
            text = json.dumps(candidate, ensure_ascii=False, default=str)
            if len(text) <= MAX_CHARS:
                return text
        trimmed.pop("rows", None)
        trimmed["truncated"] = True
        trimmed["returned_rows"] = 0
        trimmed["message"] = "结果过大，行数据已省略；请缩小查询范围或改用 count_semantic"
        return json.dumps(trimmed, ensure_ascii=False, default=str)

    trimmed["truncated"] = True
    trimmed["message"] = "结果过大，已省略部分内容；请缩小查询范围"
    fallback = json.dumps(trimmed, ensure_ascii=False, default=str)
    if len(fallback) <= MAX_CHARS:
        return fallback
    return json.dumps({"truncated": True,
                       "message": "结果过大，已省略；请缩小查询范围"},
                      ensure_ascii=False)


def _trim(result: Any) -> Any:
    if not isinstance(result, dict):
        return result
    trimmed = dict(result)
    rows = trimmed.get("rows")
    if isinstance(rows, list) and len(rows) > MAX_ROWS:
        trimmed["rows"] = rows[:MAX_ROWS]
        trimmed["truncated"] = True
    return trimmed


def _collect_citations(ctx: AssistantContext, name: str, result: Any) -> None:
    if not isinstance(result, dict):
        return
    for item in result.get("policies") or []:
        if isinstance(item, dict):
            ctx.add_citation(
                "policy",
                str(item.get("doc_code") or item.get("doc_title") or ""),
                str(item.get("section") or item.get("doc_title") or ""),
                str(item.get("content") or ""),
            )
    for item in result.get("cases") or []:
        if isinstance(item, dict):
            ctx.add_citation(
                "case",
                str(item.get("case_no") or item.get("doc_code")
                    or item.get("title") or ""),
                str(item.get("summary") or ""),
                str(item.get("content") or ""),
            )
    if name in ("get_purchase_order", "get_grn"):
        for row in result.get("rows") or []:
            ref = row.get("po_no") or row.get("grn_no")
            if ref:
                ctx.add_citation("data", str(ref), name, "")


def _run(ctx: AssistantContext, name: str, args: dict,
         fn: Callable[[], dict]) -> str:
    if ctx.expired():
        ctx.record(name, args, False, 0)
        return _dump({"error": "执行超时，已停止后续工具调用"})

    started = time.monotonic()
    try:
        result = fn()
        ok = not (isinstance(result, dict) and result.get("error"))
    except ScopeError as exc:
        result = {"error": f"数据权限不足或视图无部门归属：{exc}"}
        ok = False
    except (ValueError, KeyError) as exc:
        result = {"error": str(exc)}
        ok = False
    except Exception as exc:  # noqa: BLE001
        result = {"error": f"{type(exc).__name__}: {exc}"}
        ok = False

    duration = int((time.monotonic() - started) * 1000)
    row_count = len(result.get("rows") or []) if isinstance(result, dict) else None
    _collect_citations(ctx, name, result)
    ctx.record(name, args, ok, duration, row_count)
    trimmed = _trim(result)
    # 统一带出实际返回行数：模型直接读 returned_rows，避免逐行数错条数。
    if isinstance(trimmed, dict) and isinstance(trimmed.get("rows"), list):
        trimmed.setdefault("returned_rows", len(trimmed["rows"]))
    return _dump(trimmed)


def build_tools(ctx: AssistantContext, deps: AssistantDeps,
                roles: list[str] | None) -> list:
    names = set(allowed_tool_names(roles))
    tools: list = []

    if "query_semantic" in names:
        @tool("query_semantic")
        def query_semantic(view: str, filters: list[dict] | None = None,
                           columns: list[str] | None = None,
                           order_by: str | None = None,
                           limit: int = MAX_ROWS) -> str:
            """查询受限语义视图。view 只能是 v_ 前缀目录视图，filters 为
            [{"column": 列, "op": "=", "value": 值}]，敏感列会被拒绝。
            order_by 传 "列名" 或 "列名 asc|desc"；前 N / 最高 / 最差必须用它排序。
            truncated=true 表示只返回了部分行；returned_rows 是实际行数，
            不能当作总数。"""
            view = (view or "").strip()
            if view.startswith("sem."):
                view = view[4:]
            args = {"view": view, "filters": filters, "columns": columns,
                    "order_by": order_by, "limit": limit}

            def _query() -> dict:
                result = deps.read_view(view, filters, columns, order_by,
                                        min(max(int(limit), 1), MAX_ROWS))
                # 截断时补一个精确总数，避免模型拿前 N 行当全量
                if (isinstance(result, dict) and result.get("truncated")
                        and deps.count_view):
                    try:
                        result["total_rows"] = deps.count_view(view, filters).get("total")
                    except Exception:  # noqa: BLE001 - 统计失败不影响主查询
                        pass
                return result

            return _run(ctx, "query_semantic", args, _query)
        tools.append(query_semantic)

    if "count_semantic" in names and deps.count_view:
        @tool("count_semantic")
        def count_semantic(view: str, filters: list[dict] | None = None,
                           distinct_by: str | None = None) -> str:
            """统计满足条件的行数（不受行数上限影响）。问“多少条/多少张”直接计数；
            问“多少种/多少个不同 X”时把 X 的列名传给 distinct_by 做去重计数。"""
            view = (view or "").strip()
            if view.startswith("sem."):
                view = view[4:]
            distinct_by = (distinct_by or "").strip() or None
            args = {"view": view, "filters": filters, "distinctBy": distinct_by}
            return _run(ctx, "count_semantic", args,
                        lambda: deps.count_view(view, filters, distinct_by))
        tools.append(count_semantic)

    if "describe_view" in names and deps.describe_view:
        @tool("describe_view")
        def describe_view(view: str) -> str:
            """查看语义视图有哪些列及中文含义。写 filters 或 columns 前先调用，
            不要猜字段名（例如到货日期是 expected_date）。"""
            view = (view or "").strip()
            if view.startswith("sem."):
                view = view[4:]
            args = {"view": view}
            return _run(ctx, "describe_view", args,
                        lambda: deps.describe_view(view))
        tools.append(describe_view)

    if "get_purchase_order" in names:
        @tool("get_purchase_order")
        def get_purchase_order(po_no: str) -> str:
            """按采购单号查询订单头：供应商、下单日期、预计到货、状态。"""
            po_no = (po_no or "").strip()
            args = {"po_no": po_no}
            if not po_no:
                return _dump({"error": "po_no 不能为空"})

            def _call() -> dict:
                result = deps.read_view(
                    "v_purchase_order",
                    [{"column": "po_no", "op": "=", "value": po_no}],
                    ORDER_COLUMNS, None, 10)
                result["found"] = bool(result.get("rows"))
                return result
            return _run(ctx, "get_purchase_order", args, _call)
        tools.append(get_purchase_order)

    if "get_grn" in names:
        @tool("get_grn")
        def get_grn(grn_no: str) -> str:
            """按收货单号查询收货记录：关联采购单、收货日期、仓库、状态。"""
            grn_no = (grn_no or "").strip()
            args = {"grn_no": grn_no}
            if not grn_no:
                return _dump({"error": "grn_no 不能为空"})
            return _run(ctx, "get_grn", args,
                        lambda: deps.read_fixed(
                            "v_receipt", GRN_COLUMNS,
                            [{"column": "grn_no", "op": "=", "value": grn_no}], 20))
        tools.append(get_grn)

    if "get_inventory_batches" in names:
        @tool("get_inventory_batches")
        def get_inventory_batches(material_code: str) -> str:
            """按物料编码查询在库批次：在库数量与库龄。"""
            material_code = (material_code or "").strip()
            args = {"material_code": material_code}
            if not material_code:
                return _dump({"error": "material_code 不能为空"})
            return _run(ctx, "get_inventory_batches", args,
                        lambda: deps.read_view(
                            "v_inventory_batch",
                            [{"column": "material_code", "op": "=",
                              "value": material_code}],
                            BATCH_COLUMNS, "age_days", 200))
        tools.append(get_inventory_batches)

    if "get_stock_movement" in names:
        @tool("get_stock_movement")
        def get_stock_movement(material_code: str, days: int = 30) -> str:
            """查询物料最近 N 天的出入库流水（物理表，无部门谓词）。"""
            material_code = (material_code or "").strip()
            days = max(1, min(int(days), 365))
            args = {"material_code": material_code, "days": days}
            if not material_code:
                return _dump({"error": "material_code 不能为空"})
            return _run(ctx, "get_stock_movement", args,
                        lambda: deps.stock_movement(material_code, days))
        tools.append(get_stock_movement)

    if "stock_coverage" in names and deps.stock_coverage:
        @tool("stock_coverage")
        def stock_coverage(days: int = 90, top_n: int = 8) -> str:
            """按物料估算库存可支撑天数：在库数量 ÷ 近 N 天日均出库量。
            系统没有安全库存字段，问“库存偏低/需要补货”时用本工具给出参考清单；
            days_of_supply 越小越优先，open_qty 是在途未收数量。"""
            days = max(7, min(int(days), 365))
            top_n = max(1, min(int(top_n), 20))
            args = {"days": days, "top_n": top_n}

            def _call() -> dict:
                result = deps.stock_coverage(days, top_n)
                if isinstance(result, dict):
                    result["basis"] = (
                        f"系统没有安全库存字段；可支撑天数按“在库数量 ÷ "
                        f"近 {days} 天日均出库量”估算，仅供参考")
                return result
            return _run(ctx, "stock_coverage", args, _call)
        tools.append(stock_coverage)

    if "match_material" in names:
        @tool("match_material")
        def match_material(keyword: str, po_no: str | None = None) -> str:
            """按关键词模糊匹配物料；给 po_no 时只在该采购单行内匹配。"""
            keyword = (keyword or "").strip()
            args = {"keyword": keyword, "po_no": po_no}
            if not keyword:
                return _dump({"error": "keyword 不能为空"})
            return _run(ctx, "match_material", args,
                        lambda: deps.match_material(keyword, po_no))
        tools.append(match_material)

    if "search_policy" in names:
        @tool("search_policy")
        def search_policy(query: str, top_k: int = 4) -> str:
            """检索制度条款原文。做建议或判断合规性前必须先调用，并在回答中
            引用 doc_code 与 section。"""
            query = (query or "").strip()
            top_k = max(1, min(int(top_k), 8))
            args = {"query": query, "top_k": top_k}
            if not query:
                return _dump({"error": "query 不能为空"})
            return _run(ctx, "search_policy", args,
                        lambda: deps.search_policy(query, top_k))
        tools.append(search_policy)

    if "search_cases" in names:
        @tool("search_cases")
        def search_cases(query: str, top_k: int = 3) -> str:
            """召回相似的历史归因案例，用于参考处置方式。"""
            query = (query or "").strip()
            top_k = max(1, min(int(top_k), 5))
            args = {"query": query, "top_k": top_k}
            if not query:
                return _dump({"error": "query 不能为空"})
            return _run(ctx, "search_cases", args,
                        lambda: deps.search_cases(query, top_k))
        tools.append(search_cases)

    if "get_ap_invoice" in names:
        @tool("get_ap_invoice")
        def get_ap_invoice(invoice_no: str) -> str:
            """按发票号查询应付发票的匹配状态与关联采购单。"""
            invoice_no = (invoice_no or "").strip()
            args = {"invoice_no": invoice_no}
            if not invoice_no:
                return _dump({"error": "invoice_no 不能为空"})

            def _call() -> dict:
                result = deps.read_view(
                    "v_ap_invoice",
                    [{"column": "invoice_no", "op": "=", "value": invoice_no}],
                    AP_INVOICE_COLUMNS, None, 10)
                result["found"] = bool(result.get("rows"))
                return result
            return _run(ctx, "get_ap_invoice", args, _call)
        tools.append(get_ap_invoice)

    if "list_ap_accruals" in names:
        @tool("list_ap_accruals")
        def list_ap_accruals(period: str, status: str | None = None) -> str:
            """按期间 YYYY-MM 查询应付暂估，可按状态过滤。"""
            period = (period or "").strip()
            args = {"period": period, "status": status}
            if len(period) != 7 or period[4] != "-" or not (
                    period[:4] + period[5:]).isdigit():
                return _dump({"error": "period 格式必须为 YYYY-MM"})
            filters = [{"column": "period", "op": "=", "value": period}]
            if status:
                filters.append({"column": "status", "op": "=", "value": status})
            return _run(ctx, "list_ap_accruals", args,
                        lambda: deps.read_view(
                            "v_ap_accrual", filters, AP_ACCRUAL_COLUMNS,
                            "period", 200))
        tools.append(list_ap_accruals)

    return tools
