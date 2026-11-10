"""行级权限注入。

做法是把每个 sem 表引用替换成带谓词的子查询，而不是在外层套一个 WHERE：
外层 WHERE 要求模型把权限列选进结果集，模型一旦没选就完全失效。
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp


class ScopeError(Exception):
    pass


def apply_scope(sql: str, scope_columns: dict[str, str | None], dept_ids: list[int] | None) -> str:
    statement = sqlglot.parse_one(sql, read="postgres")

    if dept_ids is not None and not dept_ids:
        raise ScopeError("当前用户没有任何数据权限")

    replacements: list[tuple[exp.Table, str]] = []
    # 先收集再替换：find_all 是惰性遍历，边遍历边 mutate 会漏掉后续节点
    for table in list(statement.find_all(exp.Table)):
        if table.db != "sem":
            continue
        key = f"sem.{table.name}"
        if key not in scope_columns:
            raise ScopeError(f"视图 {key} 未在元数据目录中登记")
        column = scope_columns[key]
        if column is None:
            if dept_ids is not None:
                raise ScopeError(f"视图 {key} 需要全量数据权限")
            continue
        if dept_ids is None:
            continue
        values = ", ".join(str(int(v)) for v in dept_ids)
        replacements.append((table, f"SELECT * FROM {key} WHERE {column} IN ({values})"))

    # 逆序替换，避免父节点先被替换后子节点引用失效
    for table, subquery_sql in reversed(replacements):
        subquery = sqlglot.parse_one(subquery_sql, read="postgres")
        alias = table.alias
        # 必须包成 exp.Subquery：直接放 Select 会生成 "FROM SELECT ..." 的非法 SQL；
        # 原表有显式别名时透传，否则 a.col 之类的引用会失效
        wrapped = subquery.subquery(alias=alias) if alias else subquery.subquery()
        table.replace(wrapped)

    return statement.sql(dialect="postgres")
