from app.semantic.catalog import ColumnMeta, TableMeta, build_schema_text


def _sample_tables() -> list[TableMeta]:
    return [
        TableMeta(
            table_name="v_inventory_batch",
            name_cn="批次库存",
            description="当前在库批次，含库龄与金额",
            grain="一行一个批次",
            row_scope_column="dept_id",
            columns=[
                ColumnMeta("material_name", "物料名称", ("品名", "物料"), "varchar", None, False),
                ColumnMeta("qty_on_hand", "在库数量", ("库存量", "库存"), "numeric", None, False),
            ],
        )
    ]


def test_schema_text_contains_chinese_name_and_synonyms() -> None:
    text = build_schema_text(_sample_tables())

    assert "v_inventory_batch" in text
    assert "批次库存" in text
    assert "库存量" in text


def test_schema_text_skips_sensitive_columns() -> None:
    tables = _sample_tables()
    tables[0].columns.append(
        ColumnMeta("amount", "库存金额", (), "numeric", "元", True)
    )

    text = build_schema_text(tables)

    assert "qty_on_hand" in text
    assert "amount" not in text
