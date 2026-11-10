import pytest

from app.semantic.guard import GuardError, validate_sql


def test_accepts_simple_select_on_sem() -> None:
    result = validate_sql("SELECT material_name, qty_on_hand FROM sem.v_inventory_batch")

    assert result.tables == ["sem.v_inventory_batch"]


def test_rejects_non_select() -> None:
    with pytest.raises(GuardError, match="只允许 SELECT"):
        validate_sql("DELETE FROM sem.v_inventory_batch")


def test_rejects_business_schema() -> None:
    with pytest.raises(GuardError, match="只允许引用 sem"):
        validate_sql("SELECT * FROM erp.po_order")


def test_rejects_unqualified_table() -> None:
    with pytest.raises(GuardError, match="只允许引用 sem"):
        validate_sql("SELECT * FROM v_inventory_batch")


def test_rejects_multiple_statements() -> None:
    with pytest.raises(GuardError, match="只允许单条语句"):
        validate_sql("SELECT 1; SELECT 2")


def test_rejects_blacklisted_function() -> None:
    with pytest.raises(GuardError, match="禁用函数"):
        validate_sql("SELECT pg_sleep(10)")


def test_rejects_subquery_into_erp() -> None:
    with pytest.raises(GuardError, match="只允许引用 sem"):
        validate_sql(
            "SELECT * FROM sem.v_inventory_batch WHERE material_code IN "
            "(SELECT code FROM erp.md_material)"
        )


def test_rejects_unsupported_marker() -> None:
    with pytest.raises(GuardError, match="无法用给定 schema 回答"):
        validate_sql("UNSUPPORTED")


def test_rejects_cte_that_writes() -> None:
    with pytest.raises(GuardError, match="只允许 SELECT"):
        validate_sql(
            "WITH x AS (DELETE FROM sem.v_inventory_batch RETURNING *) SELECT * FROM x"
        )
