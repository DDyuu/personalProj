import pytest

from app.mcp.query import QueryBuildError, build_semantic_query
from app.semantic.catalog import ColumnMeta, TableMeta


def _tables() -> list[TableMeta]:
    return [
        TableMeta("v_inventory_batch", "批次库存", "当前在库批次", "一行一个批次", "dept_id", [
            ColumnMeta("material_code", "物料编码", (), "varchar", None, False),
            ColumnMeta("qty_on_hand", "在库数量", (), "numeric", None, False),
            ColumnMeta("amount", "库存金额", (), "numeric", "元", True),
        ]),
        TableMeta("v_supplier_perf", "供应商表现", None, None, None, [
            ColumnMeta("supplier_name", "供应商名称", (), "varchar", None, False),
        ]),
    ]


def test_defaults_to_non_sensitive_columns() -> None:
    sql = build_semantic_query("v_inventory_batch", [], None, None, 10, _tables())

    assert "amount" not in sql
    assert "qty_on_hand" in sql
    assert "sem.v_inventory_batch" in sql


def test_rejects_sensitive_column() -> None:
    with pytest.raises(QueryBuildError, match="敏感列"):
        build_semantic_query("v_inventory_batch", [], ["amount"], None, 10, _tables())


def test_rejects_sensitive_filter_column() -> None:
    with pytest.raises(QueryBuildError, match="敏感列"):
        build_semantic_query(
            "v_inventory_batch",
            [{"column": "amount", "op": ">", "value": 1}],
            None, None, 10, _tables())


def test_rejects_unknown_view() -> None:
    with pytest.raises(QueryBuildError, match="未知视图"):
        build_semantic_query("po_order", [], None, None, 10, _tables())


def test_rejects_unknown_column() -> None:
    with pytest.raises(QueryBuildError, match="不存在列"):
        build_semantic_query("v_inventory_batch", [], ["nope"], None, 10, _tables())


def test_rejects_unknown_operator() -> None:
    with pytest.raises(QueryBuildError, match="操作符"):
        build_semantic_query(
            "v_inventory_batch",
            [{"column": "qty_on_hand", "op": "or 1=1", "value": 1}],
            None, None, 10, _tables())


def test_clamps_limit() -> None:
    sql = build_semantic_query("v_inventory_batch", [], None, None, 99999, _tables(), 1000)

    assert "LIMIT 1000" in sql.upper()


def test_builds_in_filter_with_quoted_values() -> None:
    sql = build_semantic_query(
        "v_inventory_batch",
        [{"column": "material_code", "op": "in", "value": ["M-01", "M-02"]}],
        ["material_code"], None, 5, _tables())

    assert "IN (" in sql.upper()
    assert "'M-01'" in sql


def test_rejects_sensitive_order_by() -> None:
    with pytest.raises(QueryBuildError, match="敏感列"):
        build_semantic_query("v_inventory_batch", [], None, "amount", 10, _tables())
