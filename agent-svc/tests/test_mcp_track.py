"""MCP track_business 工具测试——风险等级 TRACE、工具注册、FakeLLM 端到端。"""

from __future__ import annotations

import json

import pytest

from app.mcp import resources, tools
from app.mcp.principal import Principal, reset_current, set_current


# ---------- Fixture ----------

@pytest.fixture
def buyer():
    principal = Principal(user_id=2, user_name="buyer", dept_ids=[1, 2],
                          data_scope="dept")
    token = set_current(principal)
    yield principal
    reset_current(token)


# ---------- 辅助类 ----------

class FakeLLM:
    def __init__(self, replies: list[str]) -> None:
        self._replies = list(replies)
        self._idx = 0

    def complete(self, prompt: str) -> str:
        if self._idx < len(self._replies):
            r = self._replies[self._idx]
            self._idx += 1
            return r
        return self._replies[-1]


class _FixtureTrackTools:
    """标准 PO 追踪场景的 Fixture——query_semantic 返回唯一匹配。"""

    def query_semantic(self, run_id: str, view: str,
                       filters=None, columns=None, limit=100) -> dict:
        return {"rows": [{"po_no": "PO-2024-0157"}], "row_count": 1}

    def get_purchase_order(self, run_id: str, po_no: str) -> dict:
        return {"rows": [{"po_no": po_no, "status": "Approved"}], "found": True}

    def get_grn(self, run_id: str, grn_no: str) -> dict:
        return {"rows": [{"grn_no": grn_no, "status": "Partial"}], "found": True}

    def get_inventory_batches(self, run_id: str, material_code: str) -> dict:
        return {"rows": [{"material_code": material_code, "qty_on_hand": 50}],
                "found": True}

    def get_stock_movement(self, run_id: str, material_code: str, days=30) -> dict:
        return {"rows": [], "row_count": 0}

    def match_material(self, run_id: str, keyword: str, po_no=None) -> dict:
        return {"rows": [], "row_count": 0}


class _AmbiguousTrackTools:
    """歧义场景 Fixture——query_semantic 返回 3 个候选。"""

    def query_semantic(self, run_id: str, view: str,
                       filters=None, columns=None, limit=100) -> dict:
        return {"rows": [
            {"po_no": "PO-2024-0157"},
            {"po_no": "PO-2023-0157"},
            {"po_no": "PO-2022-0157"},
        ], "row_count": 3}

    def get_purchase_order(self, *a, **kw): return {"rows": [], "found": False}
    def get_grn(self, *a, **kw): return {"rows": [], "found": False}
    def get_inventory_batches(self, *a, **kw): return {"rows": [], "found": False}
    def get_stock_movement(self, *a, **kw): return {"rows": [], "row_count": 0}
    def match_material(self, *a, **kw): return {"rows": [], "row_count": 0}


class _FakeAudit:
    def start_run(self, *args, **kwargs) -> None:
        pass

    def tool_call(self, *args, **kwargs) -> None:
        pass


# ---------- 测试 ----------

def test_track_business_risk_is_trace() -> None:
    assert tools.TOOL_RISK["track_business"] == "TRACE"


def test_contract_tools_includes_track_business() -> None:
    payload = resources.contract_tools()
    assert payload["tools"]["track_business"]["risk"] == "TRACE"


def test_track_business_runs_offline(monkeypatch, buyer) -> None:
    """用 FakeLLM + FixtureTrackTools 跑通 track_business 完整链路。"""
    import app.mcp.tools as mcp_tools
    from app.track.service import TrackService

    fake_llm = FakeLLM([
        json.dumps({"intent_understood": "追踪 PO-2024-0157",
                    "target": {"type": "po", "ref": "PO-2024-0157"},
                    "action": {"type": "confirm"}}),
        json.dumps({"tool_calls": [
            {"tool": "get_purchase_order",
             "args": {"po_no": "PO-2024-0157"}, "reason": "r1"},
            {"tool": "get_grn",
             "args": {"grn_no": "GRN-2024-0301"}, "reason": "r2"},
        ], "finish_reason": ""}),
        json.dumps({"intent_understood": "PO-2024-0157 round2",
                    "target": {"type": "po", "ref": "PO-2024-0157"},
                    "action": {"type": "confirm"}}),
        json.dumps({"tool_calls": [], "finish_reason": "done"}),
        json.dumps({"status": "traced",
                    "timeline": [{"time": "2024-10-01", "event": "PO 审批通过",
                                  "source": "po_status"}],
                    "blockers": [{"step": "部分收货", "detail": "等补货"}],
                    "next_actions": ["催供应商"],
                    "summary": "PO 部分收货"}),
    ])

    # 替换 TrackService 的构造：注入我们的 fixture tools + FakeLLM graph
    orig_init = TrackService.__init__

    def patched_init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        self._tools = _FixtureTrackTools()
        self._audit = _FakeAudit()
        from app.track.graph import build_graph
        self._graph = build_graph(fake_llm, self._tools,
                                  max_steps=kwargs.get("max_steps", 10))

    monkeypatch.setattr(TrackService, "__init__", patched_init)

    # TrackTools 构造替换（避免连 DB）
    from app.track.tools import TrackTools
    monkeypatch.setattr(TrackTools, "__init__",
                        lambda self, *a, **kw: None)

    # MCP audit_client 返回假审计
    monkeypatch.setattr(mcp_tools, "_audit_client",
                        lambda: _FakeAudit())

    result = mcp_tools.track_business(
        intent="PO-2024-0157 卡在哪了",
        target_ref="PO-2024-0157",
    )

    assert result["status"] == "traced"
    assert len(result["tool_call_history"]) == 2
    assert result["target"]["ref"] == "PO-2024-0157"


def test_track_business_ambiguous_short_ref(monkeypatch, buyer) -> None:
    """短编号歧义 → 返回 ambiguous，tool_call_history 为空，有 candidates。"""
    import app.mcp.tools as mcp_tools
    from app.track.service import TrackService

    orig_init = TrackService.__init__

    def patched_init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        self._tools = _AmbiguousTrackTools()
        self._audit = _FakeAudit()

    monkeypatch.setattr(TrackService, "__init__", patched_init)

    from app.track.tools import TrackTools
    monkeypatch.setattr(TrackTools, "__init__",
                        lambda self, *a, **kw: None)
    monkeypatch.setattr(mcp_tools, "_audit_client",
                        lambda: _FakeAudit())

    result = mcp_tools.track_business(
        intent="PO-0157 卡在哪",
        target_ref="PO-0157",
    )

    assert result["status"] == "ambiguous"
    assert len(result["candidates"]) >= 2
    assert result["tool_call_history"] == []
