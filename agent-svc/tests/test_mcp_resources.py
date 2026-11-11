import pytest

from app.mcp import resources
from app.mcp.principal import Principal
from app.semantic.catalog import ColumnMeta, MetricMeta, TableMeta


def _catalog():
    return (
        [TableMeta("v_inventory_batch", "批次库存", "在库批次", "一行一批次", "dept_id", [
            ColumnMeta("qty_on_hand", "在库数量", (), "numeric", None, False),
            ColumnMeta("amount", "库存金额", (), "numeric", "元", True),
        ])],
        [MetricMeta("inventory_value", "库存金额", "amount 求和，不含税")],
    )


@pytest.fixture
def stub(monkeypatch):
    principal = Principal(user_id=2, user_name="buyer", dept_ids=[1, 2], data_scope="dept")
    monkeypatch.setattr(resources, "current_principal", lambda: principal)
    monkeypatch.setattr(resources, "cached_catalog", lambda dsn: _catalog())
    return principal


def test_catalog_tables_hides_sensitive_columns(stub) -> None:
    payload = resources.catalog_tables()
    columns = [c["column_name"] for t in payload["tables"] for c in t["columns"]]

    assert "qty_on_hand" in columns
    assert "amount" not in columns


def test_catalog_metrics_keeps_definition(stub) -> None:
    payload = resources.catalog_metrics()

    assert payload["metrics"][0]["code"] == "inventory_value"
    assert payload["metrics"][0]["definition_note"] == "amount 求和，不含税"


def test_attribution_report_reads_java_internal_api(stub, monkeypatch) -> None:
    seen = {}

    class _Resp:
        status_code = 200

        @staticmethod
        def json():
            return {"id": 7, "ruleCode": "R2_PRICE", "finding": "价格异常"}

    def fake_get(url, headers=None, timeout=None):
        seen["url"] = url
        seen["token"] = (headers or {}).get("X-ERP-Internal-Token")
        return _Resp()

    monkeypatch.setattr(resources.httpx, "get", fake_get)

    payload = resources.attribution_report("7")

    assert payload["available"] is True
    assert payload["report_id"] == "7"
    assert payload["ruleCode"] == "R2_PRICE"
    assert seen["url"].endswith("/internal/agent/reports/7")
    assert seen["token"] == resources.settings.erp_internal_token


def test_attribution_report_degrades_on_http_error(stub, monkeypatch) -> None:
    class _Resp:
        status_code = 404

    monkeypatch.setattr(resources.httpx, "get", lambda *a, **k: _Resp())

    payload = resources.attribution_report("99")

    assert payload["available"] is False
    assert "404" in payload["reason"]


def test_contract_matches_tool_risk(stub) -> None:
    payload = resources.contract_tools()

    assert set(payload["tools"]) == set(resources.TOOL_RISK)
    assert payload["resource_uris"] == resources.RESOURCE_URIS


def test_audit_runs_scoped_to_current_user(stub, monkeypatch) -> None:
    seen = {}

    class _Resp:
        status_code = 200

        @staticmethod
        def json():
            return [{"run_id": "r1", "mode": "mcp"}]

    def fake_get(url, headers=None, timeout=None):
        seen["url"] = url
        return _Resp()

    monkeypatch.setattr(resources.httpx, "get", fake_get)

    assert resources.audit_runs() == [{"run_id": "r1", "mode": "mcp"}]
    assert "userId=2" in seen["url"]
