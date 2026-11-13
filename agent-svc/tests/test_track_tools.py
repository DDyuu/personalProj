"""TrackTools 各方法的单元测试。

全程用 Fake AuditClient + Fake psycopg.Connection，不连真实数据库。
集成测试走 @pytest.mark.integration，无 DB 时自动 skip。
"""

from __future__ import annotations

import sys
import types
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

# 先 patch psycopg.connect，让 TrackTools._exec 不会真连库。
# 用 module-level patch 保证 import 之后替换生效。
_FETCH_RETURNS: dict[str, list[dict]] = {}  # sql 片段 -> 返回行


def _fake_connect(dsn: str, **kwargs):
    cursor = MagicMock()

    def fetchall():
        # cursor.execute 被 MagicMock 调用后 call_args 记录最后一次 execute
        try:
            sql = str(cursor.execute.call_args[0][0])
        except Exception:
            sql = ""
        for key, rows in _FETCH_RETURNS.items():
            if key in sql:
                return [dict(r) if isinstance(r, dict) else vars(r) for r in rows]
        return []

    cursor.fetchall = fetchall
    # 保留 MagicMock 默认 execute（这样 call_args 会被记录）
    cursor.execute = MagicMock()

    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    conn.cursor.return_value.__exit__.return_value = None
    conn.__enter__.return_value = conn
    conn.__exit__.return_value = None
    return conn


# 在真正 import TrackTools 之前 patch psycopg
try:
    import psycopg
    _original_connect = psycopg.connect
except ImportError:
    pass


@pytest.fixture(autouse=True)
def _patch_psycopg():
    import psycopg
    _orig = psycopg.connect
    psycopg.connect = _fake_connect
    yield
    psycopg.connect = _orig


@pytest.fixture(autouse=True)
def _reset_fetches():
    _FETCH_RETURNS.clear()
    yield
    _FETCH_RETURNS.clear()


class FakeAudit:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def tool_call(self, run_id, user_id, seq, tool_name, args, duration_ms, ok, mode="track"):
        self.calls.append({
            "run_id": run_id, "user_id": user_id, "seq": seq,
            "tool_name": tool_name, "args": args,
            "duration_ms": duration_ms, "ok": ok, "mode": mode,
        })


from app.track.tools import TrackTools


def _make_tools(audit=None, user_id=7):
    return TrackTools("postgresql://x:x@localhost/x", audit_client=audit, user_id=user_id)


def test_query_semantic_rejects_non_sem_view():
    tools = _make_tools()
    res = tools.query_semantic("r1", "public.users")
    assert res["error"].startswith("only sem.v_* views")


def test_query_semantic_runs_with_valid_view():
    _FETCH_RETURNS["sem.v_purchase_order"] = [
        {"po_no": "PO-001", "status": "APPROVED"},
    ]
    tools = _make_tools()
    res = tools.query_semantic("r1", "sem.v_purchase_order", limit=5)
    assert res["row_count"] == 1
    assert "error" not in res


def test_get_purchase_order_found():
    _FETCH_RETURNS["sem.v_purchase_order"] = [
        {"po_no": "PO-2024-0157", "status": "APPROVED"},
    ]
    tools = _make_tools()
    res = tools.get_purchase_order("r1", "PO-2024-0157")
    assert res["found"] is True
    assert res["rows"][0]["po_no"] == "PO-2024-0157"


def test_get_purchase_order_empty_po_no_errors():
    tools = _make_tools()
    res = tools.get_purchase_order("r1", "")
    assert res["found"] is False
    assert "error" in res


def test_get_grn_found():
    _FETCH_RETURNS["sem.v_receipt"] = [
        {"grn_no": "GRN-001", "po_no": "PO-001"},
    ]
    tools = _make_tools()
    res = tools.get_grn("r1", "GRN-001")
    assert res["found"] is True


def test_get_inventory_batches_found():
    _FETCH_RETURNS["sem.v_inventory_batch"] = [
        {"material_code": "M-0231", "qty_on_hand": 100},
    ]
    tools = _make_tools()
    res = tools.get_inventory_batches("r1", "M-0231")
    assert res["found"] is True


def test_get_stock_movement_returns_rows():
    _FETCH_RETURNS["v_stock_movement"] = [
        {"movement_date": "2024-10-01", "doc_no": "SO-01", "qty": -50},
    ]
    tools = _make_tools()
    res = tools.get_stock_movement("r1", "M-0231", days=15)
    assert res["row_count"] == 1
    assert "error" not in res


def test_match_material_keyword_only():
    _FETCH_RETURNS["md_material"] = [
        {"material_code": "M-0231", "material_name": "螺丝 M6"},
    ]
    tools = _make_tools()
    res = tools.match_material("r1", "螺丝")
    assert res["row_count"] == 1


def test_match_material_keyword_plus_po_no():
    _FETCH_RETURNS["po_order"] = [
        {"material_code": "M-0231", "material_name": "螺丝 M6"},
    ]
    tools = _make_tools()
    res = tools.match_material("r1", "螺丝", po_no="PO-001")
    assert res["row_count"] == 1


def test_match_material_empty_keyword():
    tools = _make_tools()
    res = tools.match_material("r1", "")
    assert "error" in res


def test_audit_client_receives_call_on_success():
    audit = FakeAudit()
    _FETCH_RETURNS["sem.v_purchase_order"] = [{"po_no": "PO-001"}]
    tools = _make_tools(audit=audit, user_id=42)
    tools.get_purchase_order("run-xyz", "PO-001")
    assert len(audit.calls) >= 1
    last = audit.calls[-1]
    assert last["run_id"] == "run-xyz"
    assert last["user_id"] == 42
    assert last["tool_name"] == "get_purchase_order"
    assert last["ok"] is True
    assert last["mode"] == "interactive"
    assert "duration_ms" in last and last["duration_ms"] >= 0


def test_audit_client_receives_call_on_failure():
    audit = FakeAudit()
    tools = _make_tools(audit=audit, user_id=42)
    # 让 psycopg 抛错
    import psycopg
    def _boom(dsn, **kw):
        raise psycopg.OperationalError("connection refused")
    psycopg.connect = _boom
    try:
        tools.get_purchase_order("run-xyz", "PO-001")
    finally:
        # 还原，autouse fixture 会在下一个测试重置
        pass
    last = audit.calls[-1]
    assert last["ok"] is False


def test_no_audit_client_does_not_crash():
    tools = TrackTools("postgresql://x:x@localhost/x")
    _FETCH_RETURNS["sem.v_purchase_order"] = [{"po_no": "PO-001"}]
    res = tools.get_purchase_order("r1", "PO-001")
    assert "error" not in res


@pytest.mark.integration
def test_get_purchase_order_integration():
    """需要真实只读 DB。无 DB 时 pytest.mark.integration 会被跳过。"""
    from app.config import settings
    tools = TrackTools(settings.ro_dsn)
    # 不关心返回值结构，只验证不崩
    tools.query_semantic("it", "sem.v_purchase_order", limit=1)


# ---------- 行级权限 ----------

SCOPE_MAP = {
    "sem.v_purchase_order": "dept_id",
    "sem.v_stock_movement": "dept_id",
    "sem.v_supplier_perf": None,
}


def _capture_tools(dept_ids, scope_columns=None):
    """构造会记录实际执行 SQL 的 TrackTools。"""
    captured: dict[str, str] = {}

    def _connect(dsn, **kwargs):
        conn = _fake_connect(dsn, **kwargs)
        cursor = conn.cursor.return_value.__enter__.return_value
        original = cursor.execute

        def _execute(sql, *args, **kwargs2):
            captured["sql"] = str(sql)
            return original(sql, *args, **kwargs2)

        cursor.execute = _execute
        return conn

    import psycopg
    psycopg.connect = _connect
    return TrackTools("postgresql://x:x@localhost/x", dept_ids=dept_ids,
                      scope_columns=SCOPE_MAP if scope_columns is None
                      else scope_columns), captured


def test_dept_scope_injected_into_semantic_query():
    tools, captured = _capture_tools([3, 4])
    res = tools.query_semantic("r1", "sem.v_purchase_order", limit=5)
    assert "error" not in res
    assert "dept_id IN (3, 4)" in captured["sql"]


def test_empty_dept_scope_is_denied():
    tools, captured = _capture_tools([])
    res = tools.query_semantic("r1", "sem.v_purchase_order")
    assert "data scope denied" in res["error"]
    assert "没有任何数据权限" in res["error"]
    assert "sql" not in captured  # 被拒绝，没有真正执行


def test_unscoped_view_is_readable_for_restricted_user():
    """聚合视图没有部门列，受限用户可读，且不注入行级谓词。"""
    tools, captured = _capture_tools([3])
    res = tools.query_semantic("r1", "sem.v_supplier_perf")
    assert "error" not in res
    assert "dept_id IN" not in captured["sql"]


def test_no_dept_scope_keeps_sql_unscoped():
    tools, captured = _capture_tools(None)
    res = tools.query_semantic("r1", "sem.v_purchase_order")
    assert "error" not in res
    assert "dept_id IN" not in captured["sql"]


def test_stock_movement_uses_scoped_sem_view():
    tools, captured = _capture_tools([2])
    res = tools.get_stock_movement("r1", "M-0231", days=7)
    assert "error" not in res
    assert "sem.v_stock_movement" in captured["sql"]
    assert "dept_id IN (2)" in captured["sql"]
