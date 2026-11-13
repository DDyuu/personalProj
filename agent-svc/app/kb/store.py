"""制度条款与归因案例的检索与归档。

混合检索：向量召回（可用时）+ ILIKE 关键词召回，两路合并去重。
中文场景下 tsquery 质量差，关键词路用 trgm 支撑的 ILIKE。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import psycopg

from app.kb.embedder import Embedder

# 中文问句没有空格，整串 ILIKE 基本命中不了制度原文；
# 这里把长片段切成 2-3 字词，再按命中词数排序。
_STOPWORDS = {
    "怎么", "如何", "什么", "哪些", "是否", "要求", "规定", "处理",
    "情况", "相关", "应该", "可以", "需要", "我们", "对于", "关于",
}


def _keywords(query: str) -> list[str]:
    parts = re.split(r"[\s,，。.;；/、|：:（）()\[\]【】\"'!?！？]+", query or "")
    words: list[str] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if len(part) <= 4:
            words.append(part)
            continue
        for size in (2, 3):
            for index in range(len(part) - size + 1):
                words.append(part[index:index + size])
    seen: set[str] = set()
    result: list[str] = []
    for word in words:
        if len(word) < 2 or word in _STOPWORDS or word in seen:
            continue
        seen.add(word)
        result.append(word)
    return result[:14]


@dataclass
class PolicyRef:
    doc_code: str
    doc_title: str
    section: str
    content: str
    score: float


@dataclass
class CaseRef:
    rule_code: str
    finding: str
    suggested_action: str | None
    score: float


class KnowledgeStore:
    def __init__(self, ro_dsn: str, rw_dsn: str, embedder: Embedder) -> None:
        self._ro_dsn = ro_dsn
        self._rw_dsn = rw_dsn
        self._embedder = embedder
        self._vector_ready = False

    def _vector_literal(self, vec: list[float]) -> str:
        return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"

    def backfill_policy_embeddings(self) -> int:
        """给 embedding 为空的条款补向量。模型不可用时跳过（保持 NULL）。"""
        try:
            with psycopg.connect(self._rw_dsn) as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT id, content FROM kb.policy_chunk WHERE embedding IS NULL")
                rows = cur.fetchall()
                if not rows:
                    self._vector_ready = True
                    return 0
                texts = [r[1] for r in rows]
                vectors = self._embedder.embed(texts)
                for (chunk_id, _), vec in zip(rows, vectors):
                    cur.execute(
                        "UPDATE kb.policy_chunk SET embedding = %s::vector WHERE id = %s",
                        (self._vector_literal(vec), chunk_id))
                conn.commit()
                self._vector_ready = True
                return len(rows)
        except Exception:
            self._vector_ready = False
            return 0

    def search_policy(self, query: str, top_k: int = 4) -> list[PolicyRef]:
        candidates: dict[int, PolicyRef] = {}
        # 向量路
        if self._vector_ready:
            try:
                qvec = self._embedder.embed_queries([query])[0]
                with psycopg.connect(self._ro_dsn) as conn, conn.cursor() as cur:
                    cur.execute(
                        "SELECT id, doc_code, doc_title, section, content, "
                        "1 - (embedding <=> %s::vector) AS score "
                        "FROM kb.policy_chunk WHERE embedding IS NOT NULL "
                        "ORDER BY embedding <=> %s::vector LIMIT %s",
                        (self._vector_literal(qvec), self._vector_literal(qvec), top_k))
                    for rid, code, title, section, content, score in cur.fetchall():
                        candidates[rid] = PolicyRef(code, title, section, content, float(score))
            except Exception:
                pass
        # 关键词路：拆词后 OR ILIKE，按命中词数加权
        try:
            words = _keywords(query) or [query]
            clauses = " OR ".join(["content ILIKE %s"] * len(words))
            params = [f"%{word}%" for word in words]
            with psycopg.connect(self._ro_dsn) as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT id, doc_code, doc_title, section, content "
                    f"FROM kb.policy_chunk WHERE {clauses} ORDER BY id LIMIT 50",
                    params)
                for rid, code, title, section, content in cur.fetchall():
                    hits = sum(1 for word in words if word in content)
                    score = 0.55 + min(hits, 5) * 0.05
                    current = candidates.get(rid)
                    if current is None or score > current.score:
                        candidates[rid] = PolicyRef(
                            code, title, section, content, score)
        except Exception:
            pass
        ranked = sorted(candidates.values(), key=lambda p: p.score, reverse=True)
        return ranked[:top_k]

    def search_cases(self, query: str, top_k: int = 3) -> list[CaseRef]:
        results: list[CaseRef] = []
        try:
            with psycopg.connect(self._ro_dsn) as conn, conn.cursor() as cur:
                if self._vector_ready:
                    qvec = self._embedder.embed_queries([query])[0]
                    cur.execute(
                        "SELECT rule_code, finding, suggested_action, "
                        "1 - (embedding <=> %s::vector) AS score "
                        "FROM kb.attribution_case WHERE embedding IS NOT NULL "
                        "ORDER BY embedding <=> %s::vector LIMIT %s",
                        (self._vector_literal(qvec), self._vector_literal(qvec), top_k))
                else:
                    like = f"%{query}%"
                    cur.execute(
                        "SELECT rule_code, finding, suggested_action, 0.5 AS score "
                        "FROM kb.attribution_case WHERE finding ILIKE %s "
                        "ORDER BY id DESC LIMIT %s",
                        (like, top_k))
                for rule, finding, action, score in cur.fetchall():
                    results.append(CaseRef(rule, finding, action, float(score)))
        except Exception:
            pass
        return results

    def save_case(self, run_id: str, rule_code: str, finding: str,
                  suggested_action: str | None) -> None:
        try:
            vec = self._embedder.embed([finding])[0] if self._vector_ready else None
            with psycopg.connect(self._rw_dsn) as conn, conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO kb.attribution_case "
                    "(run_id, rule_code, finding, suggested_action, embedding) "
                    "VALUES (%s, %s, %s, %s, %s::vector)",
                    (run_id, rule_code, finding, suggested_action,
                     self._vector_literal(vec) if vec else None))
                conn.commit()
        except Exception:
            pass  # 案例归档失败不影响归因主链路
