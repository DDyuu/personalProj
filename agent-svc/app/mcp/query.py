"""结构化语义查询构建。

MCP 不接受调用方传 SQL，只接受 视图 + 列 + 过滤条件，
由这里翻译成 SQL。列必须存在于 meta 目录，敏感列一律拒绝，
因此模型/客户端不可能通过 MCP 读到不该读的列。
"""

from __future__ import annotations

from typing import Any

from sqlglot import exp

from app.semantic.catalog import TableMeta

OPERATORS = {"=", "!=", ">", ">=", "<", "<=", "like", "in"}
_COMPARISON = {
    "=": exp.EQ,
    "!=": exp.NEQ,
    ">": exp.GT,
    ">=": exp.GTE,
    "<": exp.LT,
    "<=": exp.LTE,
}


class QueryBuildError(Exception):
    pass


def _table(tables: list[TableMeta], view: str) -> TableMeta:
    for table in tables:
        if table.table_name == view:
            return table
    raise QueryBuildError(f"未知视图：{view}")


def _column(table: TableMeta, name: str):
    for column in table.columns:
        if column.column_name == name:
            if column.is_sensitive:
                raise QueryBuildError(f"敏感列不允许访问：{name}")
            return column
    raise QueryBuildError(f"视图 {table.table_name} 不存在列 {name}")


def _condition(item: dict, table: TableMeta) -> exp.Expression:
    if not isinstance(item, dict):
        raise QueryBuildError("过滤条件必须是对象")
    name = str(item.get("column") or "")
    op = str(item.get("op") or "=").lower()
    if op not in OPERATORS:
        raise QueryBuildError(f"不支持的操作符：{op}")
    _column(table, name)

    value: Any = item.get("value")
    if op == "in":
        values = value if isinstance(value, list) else [value]
        if not values:
            raise QueryBuildError("in 条件不能为空")
        return exp.In(
            this=exp.column(name),
            expressions=[exp.convert(v) for v in values],
        )
    if op == "like":
        return exp.Like(
            this=exp.column(name),
            expression=exp.Literal.string(str(value)),
        )
    return _COMPARISON[op](this=exp.column(name), expression=exp.convert(value))


def build_semantic_query(
    view: str,
    filters: list[dict] | None,
    columns: list[str] | None,
    order_by: str | None,
    limit: int,
    tables: list[TableMeta],
    max_rows: int = 1000,
) -> str:
    table = _table(tables, view)

    selected = list(columns) if columns else [
        column.column_name for column in table.columns if not column.is_sensitive
    ]
    if not selected:
        raise QueryBuildError(f"视图 {view} 没有可查询的列")
    for name in selected:
        _column(table, name)

    statement = exp.select(*[exp.column(name) for name in selected]).from_(f"sem.{view}")
    for item in filters or []:
        statement = statement.where(_condition(item, table))

    if order_by:
        parts = str(order_by).strip().split()
        if len(parts) > 2 or (len(parts) == 2
                              and parts[1].lower() not in ("asc", "desc")):
            raise QueryBuildError("order_by 只支持 '列名' 或 '列名 asc|desc'")
        column = parts[0]
        _column(table, column)
        expression = exp.column(column)
        if len(parts) == 2 and parts[1].lower() == "desc":
            expression = expression.desc()
        statement = statement.order_by(expression)

    return statement.limit(min(int(limit), max_rows)).sql(dialect="postgres")


def build_count_query(view: str, filters: list[dict] | None,
                      tables: list[TableMeta],
                      distinct_by: str | None = None) -> str:
    """同条件精确计数；distinct_by 存在时按该列去重计数。"""
    table = _table(tables, view)
    if distinct_by:
        _column(table, distinct_by)
        target = exp.Count(this=exp.Distinct(expressions=[exp.column(distinct_by)]))
    else:
        target = exp.Count(this=exp.Star())
    statement = exp.select(exp.alias_(target, "total")).from_(f"sem.{view}")
    for item in filters or []:
        statement = statement.where(_condition(item, table))
    return statement.sql(dialect="postgres")
