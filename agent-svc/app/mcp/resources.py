"""MCP 资源。

资源是只读上下文，用来在对话前给模型「字典 + 契约」，
不参与权限注入，因此只暴露非敏感列。
"""

from __future__ import annotations

import httpx

from app.config import settings
from app.mcp.principal import current_principal
from app.mcp.tools import TOOL_RISK, get_ap_invoice
from app.semantic.catalog import cached_catalog

RESOURCE_URIS = [
    "erp://catalog/tables",
    "erp://catalog/metrics",
    "erp://report/attribution/{report_id}",
    "erp://draft/receipt/{action_id}",
    "erp://ap/invoice/{invoice_no}",
    "erp://audit/runs",
    "erp://contract/tools",
]


def catalog_tables() -> dict:
    tables, _ = cached_catalog(settings.meta_dsn)
    return {
        "tables": [
            {
                "table_name": table.table_name,
                "name_cn": table.name_cn,
                "description": table.description,
                "grain": table.grain,
                "columns": [
                    {
                        "column_name": column.column_name,
                        "name_cn": column.name_cn,
                        "data_type": column.data_type,
                        "unit": column.unit,
                    }
                    for column in table.columns
                    if not column.is_sensitive
                ],
            }
            for table in tables
        ]
    }


def catalog_metrics() -> dict:
    _, metrics = cached_catalog(settings.meta_dsn)
    return {
        "metrics": [
            {"code": m.code, "name_cn": m.name_cn, "definition_note": m.definition_note}
            for m in metrics
        ]
    }


def attribution_report(report_id: str) -> dict:
    """归因报告经 Java 内部接口读取；报告写通道只有 Java，资源只是只读门面。"""
    url = (f"{settings.erp_base_url.rstrip('/')}"
           f"/internal/agent/reports/{report_id}")
    resp = httpx.get(url,
                     headers={"X-ERP-Internal-Token": settings.erp_internal_token},
                     timeout=5)
    if resp.status_code != 200:
        return {"report_id": report_id, "available": False,
                "reason": f"report lookup failed: HTTP {resp.status_code}"}
    return {"report_id": report_id, "available": True, **resp.json()}


def receipt_draft(action_id: str) -> dict:
    """待确认草稿经 Java 内部接口读取；资源不直连业务表。"""
    url = (f"{settings.erp_base_url.rstrip('/')}"
           f"/internal/agent/actions/{action_id}")
    resp = httpx.get(url,
                     headers={"X-ERP-Internal-Token": settings.erp_internal_token},
                     timeout=5)
    if resp.status_code != 200:
        return {"action_id": action_id, "available": False,
                "reason": f"draft lookup failed: HTTP {resp.status_code}"}
    return {"action_id": action_id, "available": True, **resp.json()}


def ap_invoice(invoice_no: str) -> dict:
    """发票上下文复用 get_ap_invoice，权限与审计与工具调用保持一致。"""
    try:
        payload = get_ap_invoice(invoice_no)
    except Exception as exc:
        return {"invoice_no": invoice_no, "available": False, "reason": str(exc)}
    return {"invoice_no": invoice_no, "available": bool(payload["rows"]), **payload}


def audit_runs(limit: int = 20) -> list[dict]:
    # userId 只取自 principal，调用方无法指定他人：审计上下文不能由参数越权。
    principal = current_principal()
    url = (f"{settings.erp_base_url.rstrip('/')}/internal/agent/runs"
           f"?userId={principal.user_id}&limit={min(int(limit), 100)}")
    resp = httpx.get(
        url,
        headers={"X-ERP-Internal-Token": settings.erp_internal_token},
        timeout=5,
    )
    if resp.status_code != 200:
        return []
    return resp.json()


def contract_tools() -> dict:
    return {
        "tools": {
            name: {"risk": risk}
            for name, risk in TOOL_RISK.items()
        },
        "resource_uris": RESOURCE_URIS,
        "notes": "MCP 不提供 WRITE 工具；create_receipt_draft / extract_receipt_document 只生成待确认动作",
    }
