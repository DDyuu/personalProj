import pytest

from app.mcp import tools
from app.mcp.principal import Principal
from app.semantic.catalog import ColumnMeta, TableMeta
from app.semantic.executor import QueryResult


def _tables() -> list[TableMeta]:
    return [TableMeta("v_inventory_batch", "批次库存", None, None, "dept_id", [
        ColumnMeta("material_code", "物料编码", (), "varchar", None, False),
        ColumnMeta("qty_on_hand", "在库数量", (), "numeric", None, False),
        ColumnMeta("amount", "库存金额", (), "numeric", "元", True),
    ])]


class _FakeAudit:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def start_run(self, run_id, user_id, mode="interactive") -> None:
        self.calls.append(("run", user_id, mode))

    def tool_call(self, run_id, user_id, seq, tool_name, args, duration_ms, ok,
                  mode="interactive") -> None:
        self.calls.append(("tool", tool_name, mode, ok))


@pytest.fixture
def buyer(monkeypatch):
    principal = Principal(user_id=2, user_name="buyer", dept_ids=[1, 2], data_scope="dept")
    monkeypatch.setattr(tools, "current_principal", lambda: principal)
    monkeypatch.setattr(tools, "cached_catalog", lambda dsn: (_tables(), []))
    return principal


def test_query_semantic_injects_scope_and_audits(monkeypatch, buyer) -> None:
    fake = _FakeAudit()
    monkeypatch.setattr(tools, "_audit_client", lambda: fake)
    captured = {}

    def fake_execute(dsn, sql, max_rows):
        captured["sql"] = sql
        return QueryResult(columns=["material_code"],
                           rows=[{"material_code": "M-01"}], truncated=False)

    monkeypatch.setattr(tools, "execute", fake_execute)

    result = tools.query_semantic("v_inventory_batch", columns=["material_code"], limit=5)

    assert "dept_id IN (1, 2)" in captured["sql"]
    assert result["rows"] == [{"material_code": "M-01"}]
    assert ("run", 2, "mcp") in fake.calls
    assert ("tool", "query_semantic", "mcp", True) in fake.calls


def test_full_scope_user_skips_predicate(monkeypatch) -> None:
    admin = Principal(user_id=1, user_name="admin", dept_ids=None, data_scope="all")
    monkeypatch.setattr(tools, "current_principal", lambda: admin)
    monkeypatch.setattr(tools, "cached_catalog", lambda dsn: (_tables(), []))
    monkeypatch.setattr(tools, "_audit_client", lambda: _FakeAudit())
    captured = {}

    def fake_execute(dsn, sql, max_rows):
        captured["sql"] = sql
        return QueryResult(columns=[], rows=[], truncated=False)

    monkeypatch.setattr(tools, "execute", fake_execute)

    tools.query_semantic("v_inventory_batch", columns=["material_code"])

    assert "dept_id IN" not in captured["sql"]


def test_create_receipt_draft_only_calls_actions(monkeypatch, buyer) -> None:
    fake = _FakeAudit()
    monkeypatch.setattr(tools, "_audit_client", lambda: fake)
    posted = {}

    class _Resp:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {"id": 42}

    def fake_post(url, headers=None, json=None, timeout=None):
        posted["url"] = url
        posted["body"] = json
        return _Resp()

    monkeypatch.setattr(tools.httpx, "post", fake_post)

    result = tools.create_receipt_draft(
        "PO-2026-0001", lines=[{"material_code": "M-01", "qty": 5}])

    assert posted["url"].endswith("/internal/agent/actions")
    assert posted["body"]["actionType"] == "create_receipt_draft"
    assert result["status"] == "pending"
    assert result["action_id"] == 42
    assert ("tool", "create_receipt_draft", "mcp", True) in fake.calls


def test_no_write_tools_registered() -> None:
    assert set(tools.TOOL_RISK) == {
        "query_semantic", "get_purchase_order", "get_inventory_batches",
        "create_receipt_draft", "extract_receipt_document",
    }
    assert "WRITE" not in tools.TOOL_RISK.values()
