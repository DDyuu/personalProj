"""SQL 守卫。全部规则在服务端硬编码，不依赖模型自律。

校验顺序：语句类型 → 表归属 → 语句数量 → 函数黑名单。
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

ALLOWED_SCHEMA = "sem"
BLACKLISTED_FUNCTIONS = {
    "pg_sleep",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "lo_import",
    "lo_export",
    "dblink",
    "copy",
}


class GuardError(Exception):
    pass


@dataclass
class GuardResult:
    sql: str
    tables: list[str]


def _reject(message: str) -> None:
    raise GuardError(message)


def _function_name(func: exp.Func) -> str:
    """取函数真实名称。

    sqlglot 把非内置函数（如 pg_sleep）解析成 Anonymous，此时 sql_name() 恒为
    "ANONYMOUS"，真正的函数名保存在 this 上。
    """
    if isinstance(func, exp.Anonymous):
        return str(func.this).lower()
    return func.sql_name().lower()


def validate_sql(raw_sql: str) -> GuardResult:
    text = (raw_sql or "").strip()
    if not text:
        _reject("SQL 为空")
    if text.upper() == "UNSUPPORTED":
        _reject("无法用给定 schema 回答该问题")

    try:
        statements = sqlglot.parse(text, read="postgres")
    except sqlglot.errors.ParseError as exc:
        _reject(f"SQL 解析失败：{exc}")

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        _reject("只允许单条语句")

    statement = statements[0]
    if not isinstance(statement, exp.Select):
        _reject("只允许 SELECT")

    # CTE 里也可能藏写操作
    for node in statement.walk():
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Command)):
            _reject("只允许 SELECT")

    tables: list[str] = []
    for table in statement.find_all(exp.Table):
        db = table.db
        if db != ALLOWED_SCHEMA:
            _reject(f"只允许引用 {ALLOWED_SCHEMA}. 下的表，实际出现：{table.sql()}")
        tables.append(f"{db}.{table.name}")

    for func in statement.find_all(exp.Func):
        name = _function_name(func)
        if name in BLACKLISTED_FUNCTIONS:
            _reject(f"禁用函数：{name}")

    return GuardResult(sql=statement.sql(dialect="postgres"), tables=tables)
