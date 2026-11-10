from app.semantic.catalog import ColumnMeta, TableMeta
from app.semantic.recall import recall_tables


def _tables() -> list[TableMeta]:
    return [
        TableMeta("v_inventory_batch", "批次库存", "在库批次", "一行一个批次", "dept_id", [
            ColumnMeta("material_name", "物料名称", ("品名",), "varchar", None, False),
            ColumnMeta("qty_on_hand", "在库数量", ("库存", "库存量"), "numeric", None, False),
        ]),
        TableMeta("v_inventory_turnover", "库存周转", "按月周转率", "一行一物料一月", None, [
            ColumnMeta("turnover_ratio", "库存周转率", ("周转率",), "numeric", "次", False),
        ]),
        TableMeta("v_supplier_perf", "供应商表现", "交付及时率", "一行一供应商", None, [
            ColumnMeta("supplier_name", "供应商名称", ("供应商",), "varchar", None, False),
        ]),
        TableMeta("v_purchase_order", "采购订单", "采购单头", "一行一张采购单", "dept_id", [
            ColumnMeta("po_no", "采购单号", ("订单号",), "varchar", None, False),
            ColumnMeta("total_amount", "订单总金额", (), "numeric", "元", True),
        ]),
    ]


def test_recall_matches_chinese_name() -> None:
    result = recall_tables("库存周转率最差的物料", _tables(), limit=3)
    names = [t.table_name for t in result]

    assert "v_inventory_turnover" in names


def test_recall_matches_synonym() -> None:
    result = recall_tables("哪些供应商交期不准", _tables(), limit=3)
    names = [t.table_name for t in result]

    assert "v_supplier_perf" in names


def test_recall_falls_back_to_all_when_no_hit() -> None:
    result = recall_tables("随便看看", _tables(), limit=3)

    assert len(result) == 3


def test_recall_never_exceeds_limit() -> None:
    result = recall_tables("库存 供应商 采购 周转", _tables(), limit=2)

    assert len(result) == 2
