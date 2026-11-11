import json

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

import app.kb.bootstrap  # noqa: F401  确保 monkeypatch 目标模块已加载
import app.kb.mcp_server as srv
from app.kb.store import CaseRef, PolicyRef


class FakeStore:
    def __init__(self):
        self.calls = []

    def search_policy(self, query, top_k=4):
        self.calls.append(("search_policy", query, top_k))
        return [PolicyRef("POL-PUR-001", "采购管理办法", "4.1 价格管理",
                          "收货单价偏差超过 5% 标记价格异常", 0.9)]

    def search_cases(self, query, top_k=3):
        self.calls.append(("search_cases", query, top_k))
        return [CaseRef("R2_PRICE", "历史价格异常", "复核采购订单变更", 0.8)]


@pytest.fixture()
def fake_store(monkeypatch):
    store = FakeStore()
    monkeypatch.setattr("app.kb.bootstrap.knowledge_store", lambda: store)
    return store


def test_search_policy_tool_returns_refs(fake_store):
    data = srv.search_policy("价格异常")
    assert data["policies"][0]["doc_code"] == "POL-PUR-001"
    assert data["policies"][0]["score"] == 0.9


def test_search_cases_tool_returns_refs(fake_store):
    data = srv.search_cases("呆滞库存")
    assert data["cases"][0]["rule_code"] == "R2_PRICE"
    assert data["cases"][0]["suggested_action"] == "复核采购订单变更"


def test_top_k_is_clamped(fake_store):
    srv.search_policy("价格异常", 99)
    srv.search_cases("呆滞库存", 0)
    assert fake_store.calls[0][2] == 8
    assert fake_store.calls[1][2] == 1


def test_tools_are_reachable_over_mcp(fake_store):
    """进程内连通性：工具注册、调用与 JSON 文本回传。"""

    async def _run():
        async with create_connected_server_and_client_session(srv.kb_mcp) as session:
            tools = {t.name for t in (await session.list_tools()).tools}
            result = await session.call_tool("search_policy", {"query": "价格异常", "top_k": 2})
            return tools, result

    tools, result = anyio.run(_run)
    assert {"search_policy", "search_cases"} <= tools
    texts = [c.text for c in result.content if getattr(c, "text", None)]
    payload = json.loads(texts[0])
    assert payload["policies"][0]["doc_code"] == "POL-PUR-001"
