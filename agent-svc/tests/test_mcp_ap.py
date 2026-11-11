import pytest

from app.mcp import resources, tools
from app.mcp.principal import Principal
from app.semantic.catalog import ColumnMeta, TableMeta
from app.semantic.executor import QueryResult


def _columns(names: list[str]) -> list[ColumnMeta]:
    return [ColumnMeta(name, name, (), "varchar", None, False) for name in names]


def _tables() -> list[TableMeta]:
    return [
        TableMeta("v_ap_invoice", "应付发票", "供应商发票头", "一行一张发票", "dept_id",
                  _columns(tools.AP_INVOICE_COLUMNS)),
        TableMeta("v_ap_accrual", "应付暂估", "已收货未开票暂估", "一行一个期间采购行", "dept_id",
                  _columns(tools.AP_ACCRUAL_COLUMNS)),
    ]


class _FakeAudit:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def start_run(self, run_id, user_id, mode="interactive") -> None:
        self.calls.append(("run", user_id, mode))

    def tool_call(self, run_id, user_id, seq, tool_name, args, duration_ms, ok,
                  mode="interactive") -> None:
        self.calls.append(("tool", tool_name, mode, ok))


def _buyer() -> Principal:
    return Principal(user_id=2, user_name="buyer", dept_ids=[2], data_scope="dept")


def _patch(monkeypatch, principal: Principal,
           rows: list[dict] | None = None) -> tuple[dict, _FakeAudit]:
    audit = _FakeAudit()
    captured: dict = {}
    monkeypatch.setattr(tools, "current_principal", lambda: principal)
    monkeypatch.setattr(tools, "cached_catalog", lambda dsn: (_tables(), []))
    monkeypatch.setattr(tools, "_audit_client", lambda: audit)

    def fake_execute(dsn, sql, max_rows):
        captured["sql"] = sql
        return QueryResult(columns=list((rows or [{}])[0]), rows=list(rows or []),
                           truncated=False)

    monkeypatch.setattr(tools, "execute", fake_execute)
    return captured, audit


def test_get_ap_invoice_returns_found_with_dept_scope(monkeypatch) -> None:
    captured, audit = _patch(monkeypatch, _buyer(),
                             [{"invoice_no": "INV-001", "status_cn": "已匹配"}])

    result = tools.get_ap_invoice("INV-001")

    assert result["found"] is True
    assert result["rows"][0]["invoice_no"] == "INV-001"
    assert "invoice_no = 'INV-001'" in captured["sql"]
    assert "dept_id IN (2)" in captured["sql"]
    assert ("tool", "get_ap_invoice", "mcp", True) in audit.calls


def test_get_ap_invoice_rejects_blank_invoice_no(monkeypatch) -> None:
    _patch(monkeypatch, _buyer())

    with pytest.raises(ValueError, match="invoice_no"):
        tools.get_ap_invoice("   ")


def test_list_ap_accruals_filters_period_and_scopes(monkeypatch) -> None:
    captured, audit = _patch(monkeypatch, _buyer(), [{"period": "2026-11"}])

    result = tools.list_ap_accruals("2026-11")

    assert result["found"] is True
    assert "period = '2026-11'" in captured["sql"]
    assert "dept_id IN (2)" in captured["sql"]
    assert ("tool", "list_ap_accruals", "mcp", True) in audit.calls


def test_list_ap_accruals_applies_status_filter(monkeypatch) -> None:
    captured, _ = _patch(monkeypatch, _buyer(), [{"period": "2026-11", "status": "OPEN"}])

    result = tools.list_ap_accruals("2026-11", status="OPEN")

    assert result["found"] is True
    assert "period = '2026-11'" in captured["sql"]
    assert "status = 'OPEN'" in captured["sql"]


def test_list_ap_accruals_rejects_bad_period(monkeypatch) -> None:
    _patch(monkeypatch, _buyer())

    with pytest.raises(ValueError, match="YYYY-MM"):
        tools.list_ap_accruals("2026-1")


def test_full_scope_skips_dept_predicate(monkeypatch) -> None:
    admin = Principal(user_id=1, user_name="admin", dept_ids=None, data_scope="all")
    captured, _ = _patch(monkeypatch, admin, [{"invoice_no": "INV-001"}])

    tools.get_ap_invoice("INV-001")
    assert "dept_id" not in captured["sql"]

    tools.list_ap_accruals("2026-11")
    assert "dept_id" not in captured["sql"]


def test_ap_invoice_resource_available(monkeypatch) -> None:
    _patch(monkeypatch, _buyer(), [{"invoice_no": "INV-001"}])

    payload = resources.ap_invoice("INV-001")

    assert payload["available"] is True
    assert payload["invoice_no"] == "INV-001"
    assert payload["found"] is True
