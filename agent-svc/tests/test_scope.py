import pytest

from app.semantic.scope import ScopeError, apply_scope


def test_injects_dept_predicate_into_table_reference() -> None:
    sql = "SELECT material_name, qty_on_hand FROM sem.v_inventory_batch"

    out = apply_scope(sql, {"sem.v_inventory_batch": "dept_id"}, [1, 2])

    assert "dept_id IN (1, 2)" in out
    assert "sem.v_inventory_batch" in out


def test_injects_predicate_into_join() -> None:
    sql = (
        "SELECT a.material_name, b.turnover_ratio "
        "FROM sem.v_inventory_batch a "
        "JOIN sem.v_inventory_turnover b ON a.material_code = b.material_code"
    )

    out = apply_scope(
        sql,
        {"sem.v_inventory_batch": "dept_id", "sem.v_inventory_turnover": "dept_id"},
        [7],
    )

    assert out.count("dept_id IN (7)") == 2


def test_restricted_user_can_query_unscoped_view() -> None:
    """全局视图没有部门列，受限用户也可以读取聚合指标。"""
    sql = "SELECT supplier_name FROM sem.v_supplier_perf"

    out = apply_scope(sql, {"sem.v_supplier_perf": None}, [1])

    assert "sem.v_supplier_perf" in out
    assert "dept_id" not in out


def test_unrestricted_user_passes_unscoped_view() -> None:
    sql = "SELECT supplier_name FROM sem.v_supplier_perf"

    out = apply_scope(sql, {"sem.v_supplier_perf": None}, None)

    assert "sem.v_supplier_perf" in out


def test_empty_scope_denies_everything() -> None:
    sql = "SELECT material_name FROM sem.v_inventory_batch"

    with pytest.raises(ScopeError, match="没有任何数据权限"):
        apply_scope(sql, {"sem.v_inventory_batch": "dept_id"}, [])


def test_preserves_alias_and_stays_parseable() -> None:
    import sqlglot
    from sqlglot import exp

    sql = (
        "SELECT a.material_name, b.turnover_ratio "
        "FROM sem.v_inventory_batch a "
        "JOIN sem.v_inventory_turnover b ON a.material_code = b.material_code"
    )

    out = apply_scope(
        sql,
        {"sem.v_inventory_batch": "dept_id", "sem.v_inventory_turnover": "dept_id"},
        [1],
    )

    assert "AS a" in out
    assert "AS b" in out
    assert out.count("dept_id IN (1)") == 2
    assert isinstance(sqlglot.parse_one(out, read="postgres"), exp.Select)
