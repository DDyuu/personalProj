"""助手工具层测试：角色白名单、审计、权限错误、截断与引用。"""

from __future__ import annotations

import json
import time

from app.assistant.context import AssistantContext
from app.assistant.tools import AssistantDeps, allowed_tool_names, build_tools
from app.audit.client import AuditClient
from app.mcp.principal import Principal
from app.semantic.scope import ScopeError


def _deps(**overrides) -> AssistantDeps:
    base = {
        "read_view": lambda *args: {"columns": ["po_no"],
                                    "rows": [{"po_no": "PO-1"}],
                                    "truncated": False},
        "read_fixed": lambda *args: {"columns": ["grn_no"],
                                     "rows": [{"grn_no": "GRN-1"}],
                                     "truncated": False},
        "match_material": lambda *args: {"rows": [{"material_code": "M-1"}],
                                         "row_count": 1},
        "stock_movement": lambda *args: {"rows": [], "row_count": 0},
        "search_policy": lambda *args: {"policies": [{
            "doc_code": "POL-AR-01", "doc_title": "采购管理制度",
            "section": "3.2", "content": "超期未到货需向供应商催货"}]},
        "search_cases": lambda *args: {"cases": []},
    }
    base.update(overrides)
    return AssistantDeps(**base)


def _context(audit=None, deadline: float = 0) -> AssistantContext:
    principal = Principal(user_id=7, user_name="buyer",
                          dept_ids=[1, 2], data_scope="dept")
    return AssistantContext(principal=principal, run_id="run-1",
                            audit=audit, deadline=deadline)


def _tools(ctx, deps, roles):
    return {tool.name: tool for tool in build_tools(ctx, deps, roles)}


def test_role_whitelist():
    assert allowed_tool_names(["unknown"]) == ["search_policy"]
    assert "get_ap_invoice" not in allowed_tool_names(["buyer"])
    assert "get_ap_invoice" in allowed_tool_names(["admin"])
    assert set(allowed_tool_names(["buyer"])) < set(allowed_tool_names(["admin"]))


def test_tool_call_is_audited_with_increasing_seq():
    audit = AuditClient("", "")
    ctx = _context(audit=audit)
    tools = _tools(ctx, _deps(), ["buyer"])

    tools["get_purchase_order"].invoke({"po_no": "PO-1"})
    tools["get_grn"].invoke({"grn_no": "GRN-1"})

    assert [item["payload"]["seq"] for item in audit.pending] == [1, 2]
    assert all(item["payload"]["mode"] == "interactive"
               for item in audit.pending)
    assert [record.tool for record in ctx.records] == [
        "get_purchase_order", "get_grn"]


def test_scope_error_becomes_readable_error():
    def _raise(*args):
        raise ScopeError("当前用户没有任何数据权限")

    ctx = _context()
    tools = _tools(ctx, _deps(read_view=_raise), ["buyer"])
    payload = json.loads(tools["get_purchase_order"].invoke({"po_no": "PO-1"}))

    assert "权限" in payload["error"]
    assert ctx.records[0].ok is False


def test_rows_are_truncated():
    rows = [{"material_code": f"M-{i}"} for i in range(250)]
    ctx = _context()
    tools = _tools(ctx, _deps(
        read_view=lambda *args: {"rows": rows, "truncated": False}), ["buyer"])
    payload = json.loads(
        tools["get_inventory_batches"].invoke({"material_code": "M-1"}))

    assert len(payload["rows"]) == 200
    assert payload["truncated"] is True


def test_large_tool_output_stays_valid_json():
    rows = [{"po_no": f"PO-{i}",
             "supplier_name": "很长的供应商名称" * 6} for i in range(250)]
    ctx = _context()
    tools = _tools(ctx, _deps(
        read_view=lambda *args: {"columns": ["po_no"], "rows": rows,
                                 "truncated": False}), ["buyer"])

    text = tools["get_inventory_batches"].invoke({"material_code": "M-1"})
    payload = json.loads(text)  # 超长输出也必须是合法 JSON

    assert payload["truncated"] is True
    assert payload["returned_rows"] == len(payload["rows"])
    assert len(payload["rows"]) < 250
    assert "(结果已截断)" not in text
    assert "不要用返回行数当总数" in payload["message"]


def test_policy_citation_is_collected_from_tool_result():
    ctx = _context()
    tools = _tools(ctx, _deps(), ["buyer"])
    tools["search_policy"].invoke({"query": "催货"})

    assert ctx.citations[0].type == "policy"
    assert ctx.citations[0].ref == "POL-AR-01"
    assert ctx.citations[0].note == "3.2"


def test_expired_context_short_circuits():
    called = {"value": False}

    def _read(*args):
        called["value"] = True
        return {"rows": []}

    ctx = _context(deadline=time.monotonic() - 1)
    tools = _tools(ctx, _deps(read_view=_read), ["buyer"])
    payload = json.loads(tools["get_purchase_order"].invoke({"po_no": "PO-1"}))

    assert "超时" in payload["error"]
    assert called["value"] is False
