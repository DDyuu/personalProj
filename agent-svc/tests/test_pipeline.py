from app.llm.client import FakeLLM
from app.pipeline import Principal, run_nl2sql
from app.semantic.catalog import ColumnMeta, TableMeta


def _tables() -> list[TableMeta]:
    return [
        TableMeta("v_inventory_batch", "批次库存", "在库批次", "一行一个批次", "dept_id", [
            ColumnMeta("material_name", "物料名称", ("品名",), "varchar", None, False),
            ColumnMeta("qty_on_hand", "在库数量", ("库存", "库存量"), "numeric", None, False),
        ]),
    ]


def _principal(scope: list[int] | None = None) -> Principal:
    return Principal(user_id=1, dept_ids=scope if scope is not None else [1], data_scope="dept")


def test_pipeline_returns_guarded_sql_and_rows() -> None:
    llm = FakeLLM(["SELECT material_name, qty_on_hand FROM sem.v_inventory_batch"])

    outcome = run_nl2sql(
        question="库存有多少",
        principal=_principal(),
        tables=_tables(),
        metrics=[],
        llm=llm,
        executor=lambda sql: (["material_name", "qty_on_hand"],
                              [{"material_name": "螺栓", "qty_on_hand": 10}]),
    )

    assert "dept_id IN (1)" in outcome.sql
    assert outcome.rows == [{"material_name": "螺栓", "qty_on_hand": 10}]


def test_pipeline_retries_after_guard_error() -> None:
    llm = FakeLLM([
        "DELETE FROM sem.v_inventory_batch",
        "SELECT material_name FROM sem.v_inventory_batch",
    ])

    outcome = run_nl2sql(
        question="库存有多少",
        principal=_principal(),
        tables=_tables(),
        metrics=[],
        llm=llm,
        executor=lambda sql: (["material_name"], [("螺栓",)]),
    )

    assert outcome.retries == 1
    assert "dept_id IN (1)" in outcome.sql


def test_pipeline_gives_up_after_max_retries() -> None:
    llm = FakeLLM(["DELETE FROM sem.v_inventory_batch"])

    outcome = run_nl2sql(
        question="库存有多少",
        principal=_principal(),
        tables=_tables(),
        metrics=[],
        llm=llm,
        executor=lambda sql: ([], []),
    )

    assert outcome.error is not None
    assert outcome.sql is None


def test_pipeline_reports_unsupported() -> None:
    llm = FakeLLM(["UNSUPPORTED"])

    outcome = run_nl2sql(
        question="今天天气",
        principal=_principal(),
        tables=_tables(),
        metrics=[],
        llm=llm,
        executor=lambda sql: ([], []),
    )

    assert outcome.error is not None
    assert "无法用给定 schema 回答" in outcome.error


def test_metric_notes_match_question() -> None:
    from app.api.chat import _metric_notes
    from app.semantic.catalog import MetricMeta

    metrics = [MetricMeta("turnover_ratio", "库存周转率", "期间出库成本除以平均库存成本")]

    assert _metric_notes("上个月的库存周转率", metrics) == ["期间出库成本除以平均库存成本"]
    assert _metric_notes("库存有多少", metrics) == []
