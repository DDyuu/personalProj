"""关键词召回。8 个视图的量级下，词表匹配比向量检索更准也更可解释：
召回错了可以直接看出是哪个词命中的，向量召回错了无从调试。
"""

from app.semantic.catalog import TableMeta


def _score(question: str, table: TableMeta) -> int:
    score = 0
    if table.name_cn and table.name_cn in question:
        score += 3
    if table.table_name in question:
        score += 3
    for keyword in table.table_name.replace("v_", "").split("_"):
        if len(keyword) >= 3 and keyword in question.lower():
            score += 1
    for col in table.columns:
        if col.name_cn and col.name_cn in question:
            score += 2
        for synonym in col.synonyms:
            if synonym and synonym in question:
                score += 2
    return score


def recall_tables(question: str, tables: list[TableMeta], limit: int = 5) -> list[TableMeta]:
    scored = [(t, _score(question, t)) for t in tables]
    hits = [item for item in scored if item[1] > 0]
    hits.sort(key=lambda item: item[1], reverse=True)

    if not hits:
        return tables[:limit]
    return [table for table, _ in hits[:limit]]
