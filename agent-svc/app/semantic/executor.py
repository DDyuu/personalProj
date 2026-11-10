"""只读执行器。连接使用 erp_agent_ro，该账号只有 sem 的 SELECT，
且会话已设置 default_transaction_read_only，双重兜底。"""

from __future__ import annotations

from dataclasses import dataclass

import psycopg
import sqlglot
from sqlglot import exp


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[dict]
    truncated: bool


def enforce_limit(sql: str, max_rows: int) -> str:
    statement = sqlglot.parse_one(sql, read="postgres")
    limit = statement.args.get("limit")
    if limit is None:
        statement = statement.limit(max_rows)
    else:
        current = limit.expression
        if isinstance(current, exp.Literal) and current.is_int:
            if int(current.this) > max_rows:
                statement = statement.limit(max_rows)
        else:
            statement = statement.limit(max_rows)
    return statement.sql(dialect="postgres")


def rows_to_payload(columns: list[str], rows: list[tuple]) -> list[dict]:
    return [dict(zip(columns, row)) for row in rows]


def execute(dsn: str, sql: str, max_rows: int) -> QueryResult:
    final_sql = enforce_limit(sql, max_rows)
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(final_sql)
            columns = [d.name for d in cur.description]
            fetched = cur.fetchall()
    return QueryResult(
        columns=columns,
        rows=rows_to_payload(columns, fetched),
        truncated=len(fetched) >= max_rows,
    )
