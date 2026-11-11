"""知识库单例装配，供 MCP Server 与归因服务共用。"""

from __future__ import annotations

from functools import lru_cache

from app.config import settings
from app.kb.embedder import build_embedder
from app.kb.store import KnowledgeStore


@lru_cache(maxsize=1)
def knowledge_store() -> KnowledgeStore:
    embedder = build_embedder(settings.kb_embed_model_dir)
    store = KnowledgeStore(settings.ro_dsn, settings.kb_rw_dsn, embedder)
    store.backfill_policy_embeddings()
    return store
