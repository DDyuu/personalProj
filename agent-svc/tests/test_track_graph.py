"""追踪子图的单元测试——FakeLLM + FakeTrackTools，无真实 DB / LLM。"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.llm.client import FakeLLM
from app.track.graph import build_graph
from app.track.state import TrackState


# ---------- FakeTrackTools ----------

class FakeTrackTools:
    """零 DB 依赖的 TrackTools 替身。所有方法返回固定结构。"""

    def query_semantic(self, run_id: str, view: str,
                       filters=None, columns=None, limit=100) -> dict:
        return {"columns": ["po_no"], "rows": [{"po_no": "PO-2024-0157"}],
                "row_count": 1}

    def get_purchase_order(self, run_id: str, po_no: str) -> dict:
        return {"columns": ["po_no", "status"],
                "rows": [{"po_no": po_no, "status": "Approved"}],
                "row_count": 1, "found": True}

    def get_grn(self, run_id: str, grn_no: str) -> dict:
        return {"columns": ["grn_no", "status"],
                "rows": [], "row_count": 0, "found": False}

    def get_inventory_batches(self, run_id: str, material_code: str) -> dict:
        return {"columns": ["material_code", "qty_on_hand"],
                "rows": [{"material_code": material_code, "qty_on_hand": 0}],
                "row_count": 1, "found": True}

    def get_stock_movement(self, run_id: str, material_code: str, days=30) -> dict:
        return {"rows": [], "row_count": 0}

    def match_material(self, run_id: str, keyword: str, po_no=None) -> dict:
        return {"rows": [{"material_code": "MAT-001", "material_name": keyword,
                          "score": 0.9}],
                "row_count": 1}


# ---------- 场景 1：正常 PO 追踪 ----------

def test_po_tracking_normal_flow():
    """think→plan→act(并行 3 工具)→think→plan空→synthesize→END"""
    fake_tools = FakeTrackTools()
    fake_llm = FakeLLM(replies=[
        # think: 确认 target
        json.dumps({
            "intent_understood": "PO-2024-0157 追踪",
            "target": {"type": "po", "ref": "PO-2024-0157"},
            "action": {"type": "confirm"},
        }),
        # plan: 3 个并行工具
        json.dumps({
            "tool_calls": [
                {"tool": "get_purchase_order", "args": {"po_no": "PO-2024-0157"},
                 "reason": "查 PO 头"},
                {"tool": "get_grn", "args": {"grn_no": "GRN-2024-0001"},
                 "reason": "查收货"},
                {"tool": "get_inventory_batches", "args": {"material_code": "MAT-001"},
                 "reason": "查库存"},
            ],
            "finish_reason": "",
        }),
        # think(第 2 轮): 确认 target 仍有效
        json.dumps({
            "intent_understood": "PO-2024-0157 追踪",
            "target": {"type": "po", "ref": "PO-2024-0157"},
            "action": {"type": "confirm"},
        }),
        # plan(第 2 轮): 信息已足
        json.dumps({
            "tool_calls": [],
            "finish_reason": "done",
        }),
        # synthesize: 报告
        json.dumps({
            "status": "traced",
            "timeline": [{"time": "PO 创建", "event": "PO 审批通过",
                           "source": "po_status"}],
            "blockers": [],
            "next_actions": ["催供应商发货"],
            "summary": "PO 已审批但未收货",
        }),
    ])

    graph = build_graph(fake_llm, fake_tools, max_steps=5)
    state: TrackState = {
        "intent": "PO-2024-0157 卡在哪了",
        "target": {"type": "po", "ref": "PO-2024-0157"},
        "steps": 0,
        "user_id": 1,
        "run_id": "test-run-1",
    }
    final = graph.invoke(state)

    assert final["status"] == "traced"
    assert len(final["tool_call_history"]) == 3
    # 每个调用都有完整字段
    for h in final["tool_call_history"]:
        assert "step" in h
        assert "tool" in h
        assert "args" in h
        assert "ok" in h
        assert "duration_ms" in h
        assert h["ok"] is True

    assert final["summary"] == "PO 已审批但未收货"
    assert len(final["timeline"]) >= 1


# ---------- 场景 2：MAX_STEPS 强制收敛 ----------

def test_max_steps_forces_synthesize():
    """steps 递增到 max_steps 后路由到 synthesize，状态为 partial。"""
    fake_tools = FakeTrackTools()
    max_steps = 3

    # think 和 plan 交替输出工具调用，永远不收敛
    def _looping_think():
        return json.dumps({
            "intent_understood": "loop",
            "target": {"type": "po", "ref": "PO-0001"},
            "action": {"type": "confirm"},
        })

    def _looping_plan():
        return json.dumps({
            "tool_calls": [
                {"tool": "get_purchase_order",
                 "args": {"po_no": "PO-0001"}, "reason": "still need info"},
            ],
            "finish_reason": "",
        })

    def _synth_partial():
        return json.dumps({
            "status": "partial",
            "timeline": [],
            "blockers": [{"step": "max_steps", "detail": "步数超限"}],
            "next_actions": ["提高 max_steps 或人工复核"],
            "summary": "追踪在 max_steps 内未收敛",
        })

    # 交替：think(1) → plan(1) → think(2) → plan(2) → think(3) → plan(3) → think(4) → plan(4)
    # → act(此时 steps>=max_steps) → synthesize
    replies = []
    for _ in range(6):
        replies.append(_looping_think())
        replies.append(_looping_plan())
    replies.append(_synth_partial())

    fake_llm = FakeLLM(replies=replies)
    graph = build_graph(fake_llm, fake_tools, max_steps=max_steps)
    state: TrackState = {
        "intent": "PO-0001 在哪",
        "target": {"type": "po", "ref": "PO-0001"},
        "steps": 0,
        "user_id": 1,
        "run_id": "test-run-max",
    }
    final = graph.invoke(state)

    # synthesize 应被触发
    assert final["status"] == "partial"
    # tool_call_history 应该有多条（每次 act 都记）
    assert len(final["tool_call_history"]) >= 1


# ---------- 场景 3：歧义 → 直接 synthesize ambiguous ----------

def test_ambiguous_target_synthesizes_directly():
    """state.target 带 ambiguous + candidates → 不跑 plan/act，直接 synthesize ambiguous。"""
    fake_tools = FakeTrackTools()
    # 只需要 think 调一次就被路由到 synthesize，synthesize 不调 LLM
    fake_llm = FakeLLM(replies=[
        # think 被调用，但 state 已有 ambiguous，所以 graph 会在 route_after_think 直接 synthesize
        json.dumps({
            "intent_understood": "模糊的 PO 查询",
            "target": {"type": "po", "ref": None, "ambiguous": True,
                       "candidates": [{"ref": "PO-0157-1"}, {"ref": "PO-0157-2"}]},
            "action": {"type": "ambiguous"},
        }),
    ])

    graph = build_graph(fake_llm, fake_tools, max_steps=5)
    state: TrackState = {
        "intent": "PO-0157 卡在哪",
        "target": {"type": "po", "ref": None, "ambiguous": True,
                   "candidates": [{"ref": "PO-0157-1"}, {"ref": "PO-0157-2"}]},
        "steps": 0,
        "user_id": 1,
        "run_id": "test-run-amb",
    }
    final = graph.invoke(state)

    # 歧义状态
    assert final["status"] == "ambiguous"
    # synthesize 不调 LLM，blockers/next_actions 由代码填入
    assert len(final["blockers"]) >= 1
    assert any("歧义" in str(b.get("detail", "")) or "候选" in str(b.get("detail", ""))
               for b in final["blockers"])


# ---------- 场景 4：并行 act 后工具记录完整 ----------

def test_tool_call_history_has_all_required_fields():
    """每个 tool_call_history 条目必须有 step/tool/args/ok/duration_ms。"""
    fake_tools = FakeTrackTools()
    fake_llm = FakeLLM(replies=[
        json.dumps({
            "intent_understood": "PO-0002",
            "target": {"type": "po", "ref": "PO-0002"},
            "action": {"type": "confirm"},
        }),
        json.dumps({
            "tool_calls": [
                {"tool": "get_purchase_order",
                 "args": {"po_no": "PO-0002"}, "reason": "r1"},
                {"tool": "get_inventory_batches",
                 "args": {"material_code": "MAT-01"}, "reason": "r2"},
            ],
            "finish_reason": "",
        }),
        json.dumps({
            "intent_understood": "PO-0002",
            "target": {"type": "po", "ref": "PO-0002"},
            "action": {"type": "confirm"},
        }),
        json.dumps({"tool_calls": [], "finish_reason": "done"}),
        json.dumps({
            "status": "traced", "timeline": [], "blockers": [],
            "next_actions": [], "summary": "done",
        }),
    ])

    graph = build_graph(fake_llm, fake_tools, max_steps=5)
    final = graph.invoke({
        "intent": "PO-0002 追踪",
        "target": {"type": "po", "ref": "PO-0002"},
        "steps": 0, "user_id": 1, "run_id": "test-hist",
    })

    assert len(final["tool_call_history"]) == 2
    required_keys = {"step", "tool", "args", "ok", "duration_ms"}
    for entry in final["tool_call_history"]:
        missing = required_keys - set(entry.keys())
        assert not missing, f"缺少字段: {missing}"
        assert isinstance(entry["duration_ms"], int)
        assert isinstance(entry["ok"], bool)


# ---------- 场景 5：未知工具白名单过滤 ----------

def test_unknown_tool_filtered_by_whitelist():
    """plan 输出未知工具 → act 里记录 ok=False，不崩。"""
    fake_tools = FakeTrackTools()
    fake_llm = FakeLLM(replies=[
        json.dumps({
            "intent_understood": "PO-X",
            "target": {"type": "po", "ref": "PO-X"},
            "action": {"type": "confirm"},
        }),
        json.dumps({
            "tool_calls": [
                {"tool": "get_purchase_order",
                 "args": {"po_no": "PO-X"}, "reason": "ok"},
                {"tool": "totally_unknown_tool",
                 "args": {"x": 1}, "reason": "bad"},
            ],
            "finish_reason": "",
        }),
        json.dumps({"tool_calls": [], "finish_reason": "done"}),
        json.dumps({
            "status": "traced", "timeline": [], "blockers": [],
            "next_actions": [], "summary": "done",
        }),
    ])

    graph = build_graph(fake_llm, fake_tools, max_steps=5)
    final = graph.invoke({
        "intent": "PO-X", "target": {"type": "po", "ref": "PO-X"},
        "steps": 0, "user_id": 1, "run_id": "test-whitelist",
    })

    # 白名单过滤后只剩 get_purchase_order（plan 里的 clean_calls 过滤了未知工具）
    # 所以 tool_call_history 只有 1 条
    assert len(final["tool_call_history"]) == 1
    assert final["tool_call_history"][0]["tool"] == "get_purchase_order"


# ---------- 场景 6：synthesize LLM 回复不可解析 → partial 兜底 ----------

def test_synthesize_parse_error_falls_back_to_partial():
    """synthesize LLM 输出垃圾 JSON → partial 兜底。"""
    fake_tools = FakeTrackTools()
    fake_llm = FakeLLM(replies=[
        json.dumps({
            "intent_understood": "PO-Y",
            "target": {"type": "po", "ref": "PO-Y"},
            "action": {"type": "confirm"},
        }),
        json.dumps({"tool_calls": [], "finish_reason": "done"}),
        # synthesize: 垃圾 JSON，重试后仍垃圾 → partial 兜底
        "not json at all",
        "also garbage",
    ])

    graph = build_graph(fake_llm, fake_tools, max_steps=5)
    final = graph.invoke({
        "intent": "PO-Y", "target": {"type": "po", "ref": "PO-Y"},
        "steps": 0, "user_id": 1, "run_id": "test-synth-fallback",
    })

    assert final["status"] == "partial"
    assert final["summary"]
    assert len(final["blockers"]) >= 1
