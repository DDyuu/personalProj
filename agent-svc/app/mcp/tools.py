"""MCP 工具实现。

READ 走 sem 语义视图，复用 guard + scope + executor；
DRAFT 只写待确认动作，业务表由 Java 独占写入。
每次工具调用都会创建一条 mode='mcp' 的 run 并记录一次 tool_call，不存在旁路。
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx

from app.audit.client import AuditClient
from app.config import settings
from app.mcp.principal import Principal, current_principal
from app.mcp.query import build_semantic_query
from app.semantic.catalog import cached_catalog
from app.semantic.executor import execute
from app.semantic.guard import validate_sql
from app.semantic.scope import apply_scope

logger = logging.getLogger(__name__)

TOOL_RISK = {
    "query_semantic": "READ",
    "get_purchase_order": "READ",
    "get_inventory_batches": "READ",
    "get_ap_invoice": "READ",
    "list_ap_accruals": "READ",
    "create_receipt_draft": "DRAFT",
    "extract_receipt_document": "DRAFT",
    "track_business": "TRACE",
}

MAX_FILTERS = 8

# 只列 meta.column_catalog 中登记且非敏感的列：query 构建器按目录校验列名，
# 视图里存在但未登记的列（如 line_count、in_date）无法通过校验。
ORDER_COLUMNS = ["po_no", "supplier_name", "order_date", "expected_date", "status"]
BATCH_COLUMNS = ["material_code", "material_name", "qty_on_hand", "age_days"]
# v_ap_invoice 只登记了 status_cn（状态中文名），status 码与 amount_total（敏感）不可用。
AP_INVOICE_COLUMNS = ["invoice_no", "supplier_name", "po_no", "invoice_date", "status_cn"]
# v_ap_accrual 的 amount 为敏感列，不能进入 SELECT。
AP_ACCRUAL_COLUMNS = ["period", "po_no", "supplier_name", "material_code",
                      "material_name", "qty", "unit_price", "status"]

PERIOD_PATTERN = re.compile(r"\d{4}-\d{2}")

DRAFT_MESSAGE = "已生成待确认收货草稿，需人工审批后才会写入业务数据"


@dataclass
class Filter:
    column: str
    op: str = "="
    value: Any = field(default=None)


def _audit_client() -> AuditClient:
    return AuditClient(settings.erp_base_url, settings.erp_internal_token)


def _record(tool_name: str, args: dict, fn: Callable[[str], dict],
            principal: Principal, strict: bool) -> dict:
    run_id = str(uuid.uuid4())
    client = _audit_client()
    try:
        client.start_run(run_id, principal.user_id, mode="mcp")
    except Exception:
        if strict:
            raise
        logger.warning("MCP 审计 start_run 失败，只读工具继续执行", exc_info=True)

    started = time.monotonic()
    try:
        result = fn(run_id)
    except Exception:
        _safe_tool_call(client, run_id, principal, tool_name, args, started, False)
        raise
    _safe_tool_call(client, run_id, principal, tool_name, args, started, True)
    return result


def _safe_tool_call(client: AuditClient, run_id: str, principal: Principal,
                    tool_name: str, args: dict, started: float, ok: bool) -> None:
    try:
        client.tool_call(run_id, principal.user_id, 1, tool_name, args,
                         int((time.monotonic() - started) * 1000), ok, mode="mcp")
    except Exception:
        logger.warning("MCP 审计 tool_call 失败", exc_info=True)


def _read(principal: Principal, view: str, filters: list[dict], columns: list[str] | None,
          order_by: str | None, limit: int) -> dict:
    tables, _ = cached_catalog(settings.meta_dsn)
    sql = build_semantic_query(view, filters, columns, order_by, limit, tables, settings.max_rows)
    guarded = validate_sql(sql)
    # 权限列按完整目录构建：apply_scope 遇到目录里没有的视图会直接拒绝
    scope_columns = {f"sem.{table.table_name}": table.row_scope_column for table in tables}
    dept_ids = None if principal.data_scope == "all" else (principal.dept_ids or [])
    scoped = apply_scope(guarded.sql, scope_columns, dept_ids)
    result = execute(settings.ro_dsn, scoped, settings.max_rows)
    return {"view": view, "sql": scoped, "columns": result.columns,
            "rows": result.rows, "truncated": result.truncated}


def _normalize(filters: list[Filter | dict] | None) -> list[dict]:
    items: list[dict] = []
    for item in filters or []:
        if isinstance(item, Filter):
            items.append({"column": item.column, "op": item.op, "value": item.value})
        elif isinstance(item, dict):
            items.append(dict(item))
        else:
            raise ValueError("过滤条件必须是 Filter 或对象")
    if len(items) > MAX_FILTERS:
        raise ValueError(f"过滤条件最多 {MAX_FILTERS} 个")
    return items


def query_semantic(view: str, filters: list[Filter | dict] | None = None,
                   columns: list[str] | None = None, order_by: str | None = None,
                   limit: int = 100) -> dict:
    principal = current_principal()
    items = _normalize(filters)
    args = {"view": view, "filters": items, "columns": columns,
            "orderBy": order_by, "limit": limit}
    return _record(
        "query_semantic", args,
        lambda run_id: _read(principal, view, items, columns, order_by, limit),
        principal, strict=False,
    )


def get_purchase_order(po_no: str) -> dict:
    po_no = (po_no or "").strip()
    if not po_no:
        raise ValueError("po_no 不能为空")

    principal = current_principal()
    filters = [{"column": "po_no", "op": "=", "value": po_no}]
    result = _record(
        "get_purchase_order", {"po_no": po_no},
        lambda run_id: _read(principal, "v_purchase_order", filters,
                             ORDER_COLUMNS, None, 10),
        principal, strict=False,
    )
    result["found"] = bool(result["rows"])
    return result


def get_inventory_batches(material_code: str) -> dict:
    material_code = (material_code or "").strip()
    if not material_code:
        raise ValueError("material_code 不能为空")

    principal = current_principal()
    filters = [{"column": "material_code", "op": "=", "value": material_code}]
    result = _record(
        "get_inventory_batches", {"material_code": material_code},
        lambda run_id: _read(principal, "v_inventory_batch", filters,
                             BATCH_COLUMNS, "age_days", 200),
        principal, strict=False,
    )
    result["found"] = bool(result["rows"])
    return result


def get_ap_invoice(invoice_no: str) -> dict:
    invoice_no = (invoice_no or "").strip()
    if not invoice_no:
        raise ValueError("invoice_no 不能为空")

    principal = current_principal()
    filters = [{"column": "invoice_no", "op": "=", "value": invoice_no}]
    result = _record(
        "get_ap_invoice", {"invoice_no": invoice_no},
        lambda run_id: _read(principal, "v_ap_invoice", filters,
                             AP_INVOICE_COLUMNS, None, 10),
        principal, strict=False,
    )
    result["found"] = bool(result["rows"])
    return result


def list_ap_accruals(period: str, status: str | None = None) -> dict:
    period = (period or "").strip()
    if not PERIOD_PATTERN.fullmatch(period):
        raise ValueError("period 格式必须为 YYYY-MM，例如 2026-11")

    status = (status or "").strip() or None
    filters = [{"column": "period", "op": "=", "value": period}]
    if status:
        filters.append({"column": "status", "op": "=", "value": status})

    principal = current_principal()
    result = _record(
        "list_ap_accruals", {"period": period, "status": status},
        lambda run_id: _read(principal, "v_ap_accrual", filters,
                             AP_ACCRUAL_COLUMNS, "period", 200),
        principal, strict=False,
    )
    result["found"] = bool(result["rows"])
    return result


def create_receipt_draft(po_no: str, receipt_date: str | None = None,
                         lines: list[dict] | None = None, note: str | None = None) -> dict:
    po_no = (po_no or "").strip()
    if not po_no:
        raise ValueError("po_no 不能为空")
    if len(po_no) > 32:
        raise ValueError("po_no 长度不能超过 32")

    principal = current_principal()
    draft_lines = list(lines or [])
    payload = {"poNo": po_no, "receiptDate": receipt_date,
               "lines": draft_lines, "note": note}
    args = {"po_no": po_no, "receipt_date": receipt_date,
            "lines": draft_lines, "note": note}
    return _record(
        "create_receipt_draft", args,
        lambda run_id: _post_action(run_id, payload),
        principal, strict=True,
    )


def _post_action(run_id: str, payload: dict) -> dict:
    resp = httpx.post(
        f"{settings.erp_base_url.rstrip('/')}/internal/agent/actions",
        headers={"X-ERP-Internal-Token": settings.erp_internal_token},
        json={"runId": run_id, "actionType": "create_receipt_draft", "payload": payload},
        timeout=10,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"动作请求失败：HTTP {resp.status_code} {resp.text[:200]}")
    return {"action_id": resp.json().get("id"), "status": "pending",
            "message": DRAFT_MESSAGE}


def _entry_service():
    """MCP 复用与 HTTP 入口相同的编排；审计仍由 EntryService 负责。"""
    from app.entry.erp_client import ErpInternalClient
    from app.entry.lookup import DbEntryLookup
    from app.entry.service import EntryService
    from app.llm.client import build_llm

    return EntryService(
        lookup=DbEntryLookup(settings.ro_dsn),
        llm=build_llm(settings.llm_base_url, settings.llm_api_key,
                      settings.llm_model, settings.llm_timeout_seconds),
        audit=_audit_client(),
        erp=ErpInternalClient(settings.erp_base_url, settings.erp_internal_token),
    )


def extract_receipt_document(file_name: str, content_type: str,
                             content_b64: str) -> dict:
    """从送货单文档抽取收货草稿（DRAFT）。

    不套 _record：EntryService 内部已经以 mode='mcp' 建一条 run，
    并记录 extract_document / create_receipt_draft 两次 tool_call。
    外面再包一层会产生两条 run，审计链反而断裂。
    """
    from app.entry.service import ExtractCommand

    file_name = (file_name or "").strip()
    if not file_name:
        raise ValueError("file_name 不能为空")
    if not content_b64:
        raise ValueError("content_b64 不能为空")

    principal = current_principal()
    result = _entry_service().extract(ExtractCommand(
        user_id=principal.user_id,
        file_name=file_name,
        content_type=content_type or "text/plain",
        content_b64=content_b64,
        data_scope=principal.data_scope,
        dept_ids=principal.dept_ids,
        mode="mcp",
    ))
    return {
        "action_id": result["actionId"],
        "status": "pending",
        "extract_mode": result["extractMode"],
        "draft": result["draft"],
        "message": DRAFT_MESSAGE,
    }


def track_business(intent: str, target_ref: str | None = None) -> dict:
    """业务对象追踪（只读，不写业务表）。

    内部创建 TrackService 并启动 LangGraph 子图，可能产生多条 tool_call 流水。
    审计由 TrackService 内部以 mode='mcp_track' 登记一条 run + 每步 tool_call，
    外层不再包一层 _record 避免双 run。

    Args:
        intent: 用户原始意图，如 "PO-2024-0157 卡在哪了"。
        target_ref: 可选的显式业务对象标识，如 "PO-2024-0157"。
    """
    from app.config import settings
    from app.llm.client import build_llm
    from app.track.service import TrackService
    from app.track.tools import TrackTools

    principal = current_principal()

    service = TrackService(
        llm=build_llm(settings.llm_base_url, settings.llm_api_key,
                      settings.llm_model, settings.llm_timeout_seconds),
        tools=TrackTools(settings.ro_dsn, audit_client=_audit_client(),
                         user_id=principal.user_id),
        audit=_audit_client(),
        max_steps=10,
        total_timeout=30.0,
    )
    return service.run(
        intent=intent,
        target_ref=target_ref,
        user_id=principal.user_id,
        data_scope=principal.data_scope,
    )
