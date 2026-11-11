"""TrackState 初始化与字段默认值验证。"""

from app.track.state import TrackState


def test_empty_init_is_valid_typeddict():
    state: TrackState = {}
    assert isinstance(state, dict)
    assert state == {}


def test_minimal_init_with_intent():
    state: TrackState = {"intent": "PO-2024-0157 卡在哪了"}
    assert state["intent"] == "PO-2024-0157 卡在哪了"
    assert "target" not in state  # total=False 不自动补


def test_full_init_all_accepted_fields():
    state: TrackState = {
        "intent": "追踪 PO-2024-0157",
        "target": {"type": "po", "ref": "PO-2024-0157", "ambiguous": False},
        "steps": 0,
        "max_steps": 10,
        "action": {"tool_calls": [{"tool": "get_purchase_order", "args": {"po_no": "PO-2024-0157"}}]},
        "observations": ["已识别 PO 号"],
        "tool_call_history": [],
        "timeline": [],
        "blockers": [],
        "next_actions": ["催供应商"],
        "status": "running",
        "errors": [],
        "user_id": 42,
        "run_id": "abc-123",
    }
    assert state["status"] == "running"
    assert state["target"]["ref"] == "PO-2024-0157"
    assert len(state) == 14


def test_target_none_allowed_when_unclear():
    state: TrackState = {
        "intent": "查一下那个 PO",
        "target": None,
        "status": "ambiguous",
    }
    assert state["target"] is None
    assert state["status"] == "ambiguous"


def test_all_status_values_accept_typeddict():
    for s in ("running", "traced", "partial", "unresolved", "ambiguous"):
        state: TrackState = {"status": s}
        assert state["status"] == s
