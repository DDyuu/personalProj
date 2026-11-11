"""从 meta schema 读取表、列、指标目录，并渲染成 LLM 可读的 schema 文本。

敏感列不会进入渲染结果：模型看不到它们，就不可能生成访问它们的 SQL。
"""

from dataclasses import dataclass, field

import psycopg


@dataclass
class ColumnMeta:
    column_name: str
    name_cn: str
    synonyms: tuple[str, ...]
    data_type: str | None
    unit: str | None
    is_sensitive: bool


@dataclass
class TableMeta:
    table_name: str
    name_cn: str
    description: str | None
    grain: str | None
    row_scope_column: str | None
    columns: list[ColumnMeta] = field(default_factory=list)


@dataclass
class MetricMeta:
    code: str
    name_cn: str
    definition_note: str | None


def load_catalog(dsn: str) -> tuple[list[TableMeta], list[MetricMeta]]:
    tables: dict[str, TableMeta] = {}
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT table_name, name_cn, description, grain, row_scope_column "
                "FROM meta.table_catalog ORDER BY table_name"
            )
            for table_name, name_cn, desc, grain, scope_col in cur.fetchall():
                tables[table_name] = TableMeta(
                    table_name=table_name,
                    name_cn=name_cn,
                    description=desc,
                    grain=grain,
                    row_scope_column=scope_col,
                )

            cur.execute(
                "SELECT table_name, column_name, name_cn, synonyms, data_type, unit, is_sensitive "
                "FROM meta.column_catalog ORDER BY table_name, id"
            )
            for table_name, col, name_cn, synonyms, dtype, unit, sensitive in cur.fetchall():
                if table_name in tables:
                    tables[table_name].columns.append(
                        ColumnMeta(col, name_cn, tuple(synonyms or ()), dtype, unit, sensitive)
                    )

            cur.execute("SELECT code, name_cn, definition_note FROM meta.metric ORDER BY code")
            metrics = [MetricMeta(*row) for row in cur.fetchall()]

    return list(tables.values()), metrics


def build_schema_text(tables: list[TableMeta]) -> str:
    lines: list[str] = []
    for table in tables:
        lines.append(f"表 sem.{table.table_name}（{table.name_cn}）：{table.description or ''}")
        lines.append(f"  粒度：{table.grain or '未定义'}")
        for col in table.columns:
            if col.is_sensitive:
                continue
            alias = "/".join(col.synonyms) if col.synonyms else ""
            unit = f" 单位:{col.unit}" if col.unit else ""
            alias_part = f" 同义词:{alias}" if alias else ""
            lines.append(
                f"  - {col.column_name} {col.data_type or ''} 「{col.name_cn}」{alias_part}{unit}"
            )
        lines.append("")
    return "\n".join(lines).strip()


_cached_catalog: tuple[list[TableMeta], list[MetricMeta]] | None = None


def cached_catalog(dsn: str) -> tuple[list[TableMeta], list[MetricMeta]]:
    """进程内缓存元数据目录。MCP 与 /chat 共用，避免每次请求都打 meta schema。"""
    global _cached_catalog
    if _cached_catalog is None:
        _cached_catalog = load_catalog(dsn)
    return _cached_catalog
