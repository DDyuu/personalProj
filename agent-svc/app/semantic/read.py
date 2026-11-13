"""语义视图读取的共享入口。

MCP 工具与对话式助手复用同一套列级校验、行级权限与只读执行，
避免出现两套权限口径。调用方只描述视图、列与过滤条件，不能传 SQL。
"""

from __future__ import annotations

import re

from app.config import settings
from app.mcp.principal import Principal
from app.mcp.query import build_count_query, build_semantic_query
from app.semantic.catalog import cached_catalog
from app.semantic.executor import execute
from app.semantic.guard import validate_sql
from app.semantic.scope import apply_scope

_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]*$")
_VIEW = re.compile(r"^v_[a-z0-9_]+$")
_OPS = {"=", "!=", ">", ">=", "<", "<="}


def scope_columns() -> dict[str, str | None]:
    """行级权限列映射。目录里没有的视图会被 apply_scope 拒绝。"""
    tables, _ = cached_catalog(settings.meta_dsn)
    return {f"sem.{table.table_name}": table.row_scope_column for table in tables}


def _dept_ids(principal: Principal) -> list[int] | None:
    return None if principal.data_scope == "all" else (principal.dept_ids or [])


def read_scoped(principal: Principal, view: str,
                filters: list[dict] | None, columns: list[str] | None,
                order_by: str | None, limit: int, *,
                catalog_fn=cached_catalog,
                execute_fn=execute) -> dict:
    """目录驱动的语义查询：列必须在 meta.column_catalog 登记且非敏感。"""
    tables, _ = catalog_fn(settings.meta_dsn)
    sql = build_semantic_query(view, filters, columns, order_by, limit,
                               tables, settings.max_rows)
    guarded = validate_sql(sql)
    scope = {f"sem.{table.table_name}": table.row_scope_column for table in tables}
    scoped = apply_scope(guarded.sql, scope, _dept_ids(principal))
    result = execute_fn(settings.ro_dsn, scoped, settings.max_rows)
    return {"view": view, "sql": scoped, "columns": result.columns,
            "rows": result.rows, "truncated": result.truncated}


def count_scoped(principal: Principal, view: str,
                 filters: list[dict] | None,
                 distinct_by: str | None = None, *,
                 catalog_fn=cached_catalog,
                 execute_fn=execute) -> dict:
    """同条件精确计数：列校验、行级权限与只读守卫与普通查询一致。"""
    tables, _ = catalog_fn(settings.meta_dsn)
    sql = build_count_query(view, filters, tables, distinct_by)
    guarded = validate_sql(sql)
    scope = {f"sem.{table.table_name}": table.row_scope_column for table in tables}
    scoped = apply_scope(guarded.sql, scope, _dept_ids(principal))
    result = execute_fn(settings.ro_dsn, scoped, settings.max_rows)
    total = result.rows[0].get("total") if result.rows else 0
    return {"view": view, "total": int(total or 0)}


def describe_view(view: str, *, catalog_fn=cached_catalog) -> dict:
    """返回视图的非敏感列，模型在猜字段名之前应先看一眼。"""
    view = (view or "").strip()
    if view.startswith("sem."):
        view = view[4:]
    tables, _ = catalog_fn(settings.meta_dsn)
    for table in tables:
        if table.table_name == view:
            return {
                "view": view,
                "name": table.name_cn,
                "grain": table.grain,
                "columns": [
                    {"column": column.column_name, "name": column.name_cn,
                     "type": column.data_type}
                    for column in table.columns if not column.is_sensitive
                ],
            }
    return {"error": f"未知视图：{view}"}


def _literal(value: object) -> str:
    if isinstance(value, (int, float)):
        return str(value)
    escaped = str(value).replace("'", "''")
    return f"'{escaped}'"


def read_fixed(principal: Principal, view: str, columns: list[str],
               filters: list[dict] | None, limit: int) -> dict:
    """固定列查询，用于视图存在但目录未登记列的场合（如 sem.v_receipt）。

    列名来自调用方硬编码白名单，必须通过标识符校验；值统一转义，
    仍然经过 guard 与 apply_scope，不放开任意 SQL。
    """
    view = (view or "").strip()
    if not _VIEW.fullmatch(view):
        raise ValueError(f"非法视图名：{view}")
    if not columns:
        raise ValueError("columns 不能为空")
    for column in columns:
        if not _IDENTIFIER.fullmatch(column):
            raise ValueError(f"非法列名：{column}")

    allowed = set(columns)
    clauses: list[str] = []
    for item in filters or []:
        column = str(item.get("column") or "")
        op = str(item.get("op") or "=")
        if column not in allowed:
            raise ValueError(f"过滤列不在白名单内：{column}")
        if op not in _OPS:
            raise ValueError(f"不支持的操作符：{op}")
        clauses.append(f"{column} {op} {_literal(item.get('value'))}")

    sql = f"SELECT {', '.join(columns)} FROM sem.{view}"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += f" LIMIT {max(1, min(int(limit), settings.max_rows))}"

    guarded = validate_sql(sql)
    scoped = apply_scope(guarded.sql, scope_columns(), _dept_ids(principal))
    result = execute(settings.ro_dsn, scoped, settings.max_rows)
    return {"view": view, "sql": scoped, "columns": result.columns,
            "rows": result.rows, "truncated": result.truncated}
