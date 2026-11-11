"""评测脚本的快速冒烟测试——验证 FixtureTrackTools + FakeLLM + TrackService 全链路。"""

from __future__ import annotations

import json

from eval.run_track_eval import FixtureTrackTools, run_case
from app.llm.client import FakeLLM
from app.track.service import TrackService


class _NullAudit:
    def start_run(self, *args, **kwargs) -> None:
        pass

    def tool_call(self, *args, **kwargs) -> None:
        pass


def test_fixture_tools_return_fixture_data() -> None:
    """FixtureTrackTools 应该从 fixture dict 返回数据，不走 DB。"""
    fixture = {
        "query_semantic": {"rows": [{"po_no": "PO-TEST-001"}], "row_count": 1},
        "get_purchase_order": {
            "rows": [{"po_no": "PO-TEST-001", "status": "Approved"}],
            "found": True,
        },
        "get_grn": {"rows": [], "found": False},
        "get_inventory_batches": {
            "rows": [{"material_code": "MAT-001", "qty_on_hand": 100}],
            "found": True,
        },
        "get_stock_movement": {"rows": [], "row_count": 0},
        "match_material": {"rows": [{"material_code": "MAT-001"}], "row_count": 1},
    }
    tools = FixtureTrackTools(fixture)

    q = tools.query_semantic("r", "sem.v_purchase_order")
    assert q["rows"][0]["po_no"] == "PO-TEST-001"
    assert q["row_count"] == 1

    po = tools.get_purchase_order("r", "PO-TEST-001")
    assert po["found"] is True
    assert po["rows"][0]["status"] == "Approved"

    grn = tools.get_grn("r", "GRN-001")
    assert grn["found"] is False

    inv = tools.get_inventory_batches("r", "MAT-001")
    assert inv["found"] is True
    assert inv["rows"][0]["qty_on_hand"] == 100


def test_fixture_tools_missing_method_returns_empty() -> None:
    """Fixture 里没配置的方法应返回空结构，不抛。"""
    tools = FixtureTrackTools({})

    q = tools.query_semantic("r", "sem.v_purchase_order")
    assert q["rows"] == []
    assert q["row_count"] == 0

    po = tools.get_purchase_order("r", "PO-000")
    assert po["found"] is False
    assert po["rows"] == []


def test_run_case_e01_passes() -> None:
    """e01 PO 正常追踪全链路跑通：FixtureTrackTools + FakeLLM + TrackService。"""
    case = {
        "id": "e01-smoke",
        "intent": "PO-2024-0157 卡在哪了",
        "target_ref": "PO-2024-0157",
        "fixture_tools": {
            "query_semantic": {
                "rows": [{"po_no": "PO-2024-0157", "status": "Approved"}],
                "row_count": 1,
            },
            "get_purchase_order": {
                "rows": [{"po_no": "PO-2024-0157", "supplier_name": "供应商A",
                          "status": "Approved"}],
                "found": True,
            },
            "get_grn": {
                "rows": [{"grn_no": "GRN-2024-0301", "po_no": "PO-2024-0157",
                          "status": "Partial"}],
                "found": True,
            },
            "get_inventory_batches": {
                "rows": [{"material_code": "MAT-0231", "qty_on_hand": 50}],
                "found": True,
            },
        },
        "fake_llm_replies": [
            json.dumps({"intent_understood": "追踪 PO-2024-0157",
                        "target": {"type": "po", "ref": "PO-2024-0157"},
                        "action": {"type": "confirm"}}),
            json.dumps({"tool_calls": [
                {"tool": "get_purchase_order",
                 "args": {"po_no": "PO-2024-0157"}, "reason": "r1"},
                {"tool": "get_grn",
                 "args": {"grn_no": "GRN-2024-0301"}, "reason": "r2"},
                {"tool": "get_inventory_batches",
                 "args": {"material_code": "MAT-0231"}, "reason": "r3"},
            ], "finish_reason": ""}),
            json.dumps({"intent_understood": "PO-2024-0157 round2",
                        "target": {"type": "po", "ref": "PO-2024-0157"},
                        "action": {"type": "confirm"}}),
            json.dumps({"tool_calls": [], "finish_reason": "done"}),
            json.dumps({"status": "traced",
                        "timeline": [{"time": "2024-10-01", "event": "PO 审批通过",
                                      "source": "po_status"}],
                        "blockers": [{"step": "未收货", "detail": "部分收货"}],
                        "next_actions": ["催供应商"],
                        "summary": "PO 部分收货"}),
        ],
        "expected": {"status_one_of": ["traced"], "parallel_tools_gte": 3},
    }

    result = run_case(case)

    assert result["status"] == "traced"
    assert result["parallel_tools_observed"] == 3
    assert result["timeline_nonempty"] is True
    assert result["blockers_nonempty"] is True
    assert result["next_actions_nonempty"] is True


def test_run_case_e04_ambiguous_no_graph() -> None:
    """短编号歧义 → TrackService 返回 ambiguous，tool_call_history 为空。"""
    case = {
        "id": "e04-smoke",
        "intent": "PO-0157 卡在哪",
        "target_ref": "PO-0157",
        "fixture_tools": {
            "query_semantic": {
                "rows": [
                    {"po_no": "PO-2024-0157"},
                    {"po_no": "PO-2023-0157"},
                    {"po_no": "PO-2024-0157-B"},
                ],
                "row_count": 3,
            },
        },
        "fake_llm_replies": [],
        "expected": {"status_one_of": ["ambiguous"], "parallel_tools_eq": 0,
                     "candidates_gte": 2},
    }

    result = run_case(case)

    assert result["status"] == "ambiguous"
    assert result["parallel_tools_observed"] == 0
    assert result["candidates_count"] >= 2


def test_run_case_e05_max_steps_returns_partial() -> None:
    """steps 递增到 max_steps=2 后强制 synthesize，status=partial。"""
    case = {
        "id": "e05-smoke",
        "intent": "PO-LOOP 追踪",
        "target_ref": "PO-LOOP",
        "max_steps": 2,
        "fixture_tools": {
            "query_semantic": {"rows": [{"po_no": "PO-LOOP"}], "row_count": 1},
            "get_purchase_order": {
                "rows": [{"po_no": "PO-LOOP", "status": "Approved"}], "found": True,
            },
        },
        "fake_llm_replies": [
            json.dumps({"intent_understood": "loop",
                        "target": {"type": "po", "ref": "PO-LOOP"},
                        "action": {"type": "confirm"}}),
            json.dumps({"tool_calls": [
                {"tool": "get_purchase_order",
                 "args": {"po_no": "PO-LOOP"}, "reason": "round1"},
            ], "finish_reason": ""}),
            json.dumps({"intent_understood": "loop2",
                        "target": {"type": "po", "ref": "PO-LOOP"},
                        "action": {"type": "confirm"}}),
            json.dumps({"tool_calls": [
                {"tool": "get_purchase_order",
                 "args": {"po_no": "PO-LOOP"}, "reason": "round2"},
            ], "finish_reason": ""}),
            json.dumps({"status": "partial", "timeline": [],
                        "blockers": [{"step": "max_steps", "detail": "超限"}],
                        "next_actions": ["人工复核"],
                        "summary": "达到最大步数"}),
        ],
        "expected": {"status_one_of": ["partial"], "tool_call_history_nonempty": True},
    }

    result = run_case(case)

    assert result["status"] == "partial"
    assert result["tool_call_history_nonempty"] is True
