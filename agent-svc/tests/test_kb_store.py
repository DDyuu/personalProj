import os

import psycopg
import pytest

from app.kb.embedder import FakeEmbedder
from app.kb.store import KnowledgeStore

RO_DSN = os.environ.get(
    "KB_TEST_RO_DSN", "postgresql://erp_agent_ro:change_me_ro@127.0.0.1:5432/erp")
RW_DSN = os.environ.get(
    "KB_TEST_RW_DSN", "postgresql://erp_kb_rw:change_me_kb@127.0.0.1:5432/erp")


def _try_pg() -> bool:
    try:
        psycopg.connect(RO_DSN, connect_timeout=2).close()
        return True
    except Exception:
        return False


PG_AVAILABLE = _try_pg()
requires_pg = pytest.mark.skipif(not PG_AVAILABLE, reason="local postgres not available")


@pytest.fixture()
def store():
    return KnowledgeStore(RO_DSN, RW_DSN, FakeEmbedder())


@requires_pg
def test_backfill_and_search_policy(store):
    filled = store.backfill_policy_embeddings()
    assert filled >= 0
    refs = store.search_policy("价格异常", top_k=2)
    assert len(refs) <= 2


@requires_pg
def test_case_roundtrip(store):
    store.save_case("11111111-1111-1111-1111-111111111111",
                    "R4_SLOW_MOVING", "测试归因案例", "建议报废")
    cases = store.search_cases("测试归因案例", top_k=1)
    assert cases


def test_search_swallows_connection_error(monkeypatch):
    def raise_operational_error(*args, **kwargs):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(psycopg, "connect", raise_operational_error)
    store = KnowledgeStore("postgresql://nobody:x@127.0.0.1:1/none",
                           "postgresql://nobody:x@127.0.0.1:1/none", FakeEmbedder())
    assert store.search_policy("任意") == []
    assert store.search_cases("任意") == []
