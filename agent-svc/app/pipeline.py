"""NL2SQL 编排。这是确定性流水线，不是 Agent 循环：
召回 → 裁剪 → 生成 → 守卫 → 权限注入 → 执行，固定路径，失败重试最多 max_retries 次。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.llm.prompts import build_repair_prompt, build_schema_prompt
from app.semantic.catalog import MetricMeta, TableMeta, build_schema_text
from app.semantic.guard import GuardError, validate_sql
from app.semantic.recall import recall_tables
from app.semantic.scope import ScopeError, apply_scope


@dataclass
class Principal:
    user_id: int
    data_scope: str
    dept_ids: list[int] | None


@dataclass
class Nl2SqlOutcome:
    question: str
    sql: str | None = None
    columns: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    retries: int = 0
    error: str | None = None


def run_nl2sql(
    question: str,
    principal: Principal,
    tables: list[TableMeta],
    metrics: list[MetricMeta],
    llm,
    executor,
    max_retries: int = 2,
) -> Nl2SqlOutcome:
    recalled = recall_tables(question, tables, limit=5)
    schema_text = build_schema_text(recalled)
    outcome = Nl2SqlOutcome(question=question)

    scope_columns = {f"sem.{t.table_name}": t.row_scope_column for t in tables}
    dept_ids = None if principal.data_scope == "all" else principal.dept_ids

    prompt = build_schema_prompt(question, schema_text)
    last_error = ""

    for attempt in range(max_retries + 1):
        raw = llm.complete(prompt)
        try:
            guarded = validate_sql(raw)
            scoped = apply_scope(guarded.sql, scope_columns, dept_ids)
        except (GuardError, ScopeError) as exc:
            last_error = str(exc)
            outcome.retries = attempt
            prompt = build_repair_prompt(question, schema_text, raw, last_error)
            continue

        columns, rows = executor(scoped)
        outcome.sql = scoped
        outcome.columns = columns
        outcome.rows = rows
        outcome.tables = guarded.tables
        outcome.retries = attempt
        return outcome

    outcome.retries = max_retries
    outcome.error = last_error or "生成失败"
    return outcome
