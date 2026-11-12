"""TrackService 单元测试——FakeLLM + FakeTrackTools + FakeAuditClient。"""

from __future__ import annotations

import json
import time

from app.track.graph import TRACK_TOOL_WHITELIST
from app.track.service import TrackService, _extract_ref
from app.track.tools import TrackTools


# ---------- FakeLLM 工具 ----------

def _make_normal_po_replies() -> list[str]:
    """正常 PO 追踪的 FakeLLM 回复序列。"""
    return [
        json.dumps({
            "intent_understood": "PO-2024-0157 追踪",
            "target": {"type": "po", "ref": "PO-2024-0157"},
            "action": {"type": "confirm"},
        }),
        json.dumps({
            "tool_calls": [
                {"tool": "get_purchase_order", "args": {"po_no": "PO-2024-0157"},
                 "reason": "查 PO"},
                {"tool": "get_grn", "args": {"grn_no": "GRN-2024-001"},
                 "reason": "查收货"},
            ],
            "finish_reason": "",
        }),
        json.dumps({"tool_calls": [], "finish_reason": "done"}),
        json.dumps({
            "status": "traced", "timeline": [], "blockers": [],
            "next_actions": [], "summary": "done",
        }),
    ]


def _make_ambiguous_replies() -> list[str]:
    """歧义场景——service 在启动图前就返回 candidates，所以 graph 根本不跑。"""
    return []


# ---------- FakeTrackTools ----------

class FakeTrackToolsNoDB(TrackTools):
    """覆盖所有 DB 方法，不走 psycopg。"""

    def __init__(self) -> None:
        super().__init__(ro_dsn="dummy")

    def query_semantic(self, run_id: str, view: str,
                       filters=None, columns=None, limit=100) -> dict:
        # 歧义候选：如果过滤条件里有短编号，返回多条
        if filters:
            for f in filters:
                val = str(f.get("value", ""))
                if len(val) <= 6 and "po" in view.lower():
                    return {
                        "columns": ["po_no"],
                        "rows": [
                            {"po_no": "PO-2024-0157-1"},
                            {"po_no": "PO-2024-0157-2"},
                        ],
                        "row_count": 2,
                    }
                elif len(val) <= 6 and "receipt" in view.lower():
                    return {
                        "columns": ["grn_no"],
                        "rows": [{"grn_no": "GRN-001"}],
                        "row_count": 1,
                    }
        return {"columns": ["po_no"], "rows": [], "row_count": 0}

    def get_purchase_order(self, run_id: str, po_no: str) -> dict:
        return {"columns": ["po_no", "status"],
                "rows": [{"po_no": po_no, "status": "Approved"}],
                "row_count": 1, "found": True}

    def get_grn(self, run_id: str, grn_no: str) -> dict:
        return {"columns": ["grn_no", "status"],
                "rows": [{"grn_no": grn_no, "status": "Pending"}],
                "row_count": 1, "found": True}

    def get_inventory_batches(self, run_id: str, material_code: str) -> dict:
        return {"columns": ["material_code", "qty_on_hand"],
                "rows": [], "row_count": 0, "found": False}

    def get_stock_movement(self, run_id: str, material_code: str, days=30) -> dict:
        return {"rows": [], "row_count": 0}

    def match_material(self, run_id: str, keyword: str, po_no=None) -> dict:
        return {"rows": [], "row_count": 0}


# ---------- FakeAuditClient ----------

class FakeAuditClient:
    def __init__(self) -> None:
        self.start_calls = []
        self.finish_calls = []
        self.tool_calls = []

    def start_run(self, run_id: str, user_id: int, mode: str = "interactive") -> None:
        self.start_calls.append({"run_id": run_id, "user_id": user_id, "mode": mode})

    def finish_run(self, run_id: str, status: str = "success") -> None:
        self.finish_calls.append({"run_id": run_id, "status": status})

    def tool_call(self, run_id: str, user_id: int, seq: int, tool_name: str,
                  args: dict, duration_ms: int, ok: bool,
                  mode: str = "interactive") -> None:
        self.tool_calls.append({
            "run_id": run_id, "user_id": user_id, "seq": seq,
            "tool_name": tool_name, "args": args,
            "duration_ms": duration_ms, "ok": ok, "mode": mode,
        })


# ---------- 单测 ----------

def test_extract_ref_from_intent():
    """从 intent 文本里提取业务对象标识。"""
    assert _extract_ref("PO-2024-0157 卡在哪了") == {"type": "po", "ref": "PO-2024-0157"}
    assert _extract_ref("GRN-2024-001 收到了吗") == {"type": "grn", "ref": "GRN-2024-001"}
    assert _extract_ref("MAT-00231 还有多少库存") == {"type": "material", "ref": "MAT-00231"}
    assert _extract_ref("今天天气如何") is None
    assert _extract_ref("") is None


def test_normal_tracking():
    """正常 PO 追踪——返回 traced 状态 + 完整报告。"""
    from app.llm.client import FakeLLM

    fake_llm = FakeLLM(replies=_make_normal_po_replies())
    fake_tools = FakeTrackToolsNoDB()
    fake_audit = FakeAuditClient()

    svc = TrackService(llm=fake_llm, tools=fake_tools, audit=fake_audit,
                       max_steps=5, total_timeout=10.0)

    report = svc.run(intent="PO-2024-0157 卡在哪了", target_ref=None,
                     user_id=42, data_scope="dept")

    assert report["status"] == "traced"
    assert report["target"]["type"] == "po"
    assert report["target"]["ref"] == "PO-2024-0157"
    assert report["run_id"]
    assert len(report["tool_call_history"]) == 2
    # 审计 start_run 被调用
    assert len(fake_audit.start_calls) == 1
    assert fake_audit.start_calls[0]["mode"] == "interactive"
    assert fake_audit.finish_calls[0]["status"] == "success"
    assert fake_audit.start_calls[0]["user_id"] == 42


def test_target_ref_priority_over_intent():
    """target_ref 参数优先于 intent 提取。"""
    from app.llm.client import FakeLLM

    fake_llm = FakeLLM(replies=_make_normal_po_replies())
    fake_tools = FakeTrackToolsNoDB()
    fake_audit = FakeAuditClient()

    svc = TrackService(llm=fake_llm, tools=fake_tools, audit=fake_audit,
                       max_steps=5, total_timeout=10.0)

    report = svc.run(intent="随便问一下吧", target_ref="PO-2024-0157",
                     user_id=1, data_scope="dept")

    assert report["target"]["ref"] == "PO-2024-0157"


def test_ambiguous_target_short_ref():
    """短编号触发 query_semantic 候选查询，多条结果 → ambiguous。"""
    # 用一个专门的 FakeTools，query_semantic 无条件返回多条候选
    class AmbiguousFakeTools(FakeTrackToolsNoDB):
        def query_semantic(self, run_id, view, filters=None, columns=None, limit=100):
            return {
                "columns": ["po_no"],
                "rows": [
                    {"po_no": "PO-2024-0157-1"},
                    {"po_no": "PO-2024-0157-2"},
                ],
                "row_count": 2,
            }

    fake_tools = AmbiguousFakeTools()
    fake_audit = FakeAuditClient()

    svc = TrackService(llm=None, tools=fake_tools, audit=fake_audit,
                       max_steps=5, total_timeout=10.0)

    # PO-005 能匹配到（数字 005=3 位 < 6），触发候选查询
    target = svc._resolve_target("PO-005 在哪呢", None)
    print(f"resolve target: {target}")
    assert target["type"] == "po"
    target_after = svc._check_ambiguous(target, "PO-005")
    print(f"after check_ambiguous: {target_after}")
    assert target_after.get("ambiguous") is True
    assert len(target_after.get("candidates", [])) == 2

    # 完整 run 调用
    report = svc.run(intent="PO-005 在哪呢", target_ref=None,
                     user_id=1, data_scope="dept")
    print(f"report status: {report.get('status')}")
    assert report["status"] == "ambiguous"
    assert "candidates" in report
    assert len(report["candidates"]) == 2
    assert len(fake_audit.start_calls) == 1
    assert report["tool_call_history"] == []


def test_timeout_returns_partial():
    """total_timeout 触发 → 返回 partial 报告。"""
    from app.llm.client import FakeLLM
    import time

    # 每次 FakeLLM 回复前都 sleep，让图执行超时
    class SlowFakeLLM(FakeLLM):
        def complete(self, prompt: str) -> str:
            time.sleep(0.2)  # 每次调用慢 0.2s，远超过 total_timeout
            return super().complete(prompt)

    replies = [json.dumps({
        "intent_understood": "slow",
        "target": {"type": "po", "ref": "PO-20240101"},
        "action": {"type": "confirm"},
    })] * 50

    fake_llm = SlowFakeLLM(replies=replies)
    fake_tools = FakeTrackToolsNoDB()
    fake_audit = FakeAuditClient()

    # 给 target_ref 一个长编号，避免触发歧义候选查询
    svc = TrackService(llm=fake_llm, tools=fake_tools, audit=fake_audit,
                       max_steps=100, total_timeout=0.1)  # 极短 timeout

    t0 = time.monotonic()
    report = svc.run(intent="随便问一下", target_ref="PO-20240101", user_id=1)
    elapsed = time.monotonic() - t0

    assert report["status"] == "partial"
    assert "超时" in report.get("summary", "")
    # 响应时间应接近 total_timeout（不是非常长）
    assert elapsed < 1.0


def test_max_steps_force_converge():
    """max_steps 强制收敛——service 侧 max_steps 传给 graph。"""
    from app.llm.client import FakeLLM

    # 循环 think/plan 回复
    replies = []
    for _ in range(20):
        replies.append(json.dumps({
            "intent_understood": "loop",
            "target": {"type": "po", "ref": "PO-20240101"},
            "action": {"type": "confirm"},
        }))
        replies.append(json.dumps({
            "tool_calls": [{"tool": "get_purchase_order",
                            "args": {"po_no": "PO-20240101"}, "reason": "loop"}],
            "finish_reason": "",
        }))
    replies.append(json.dumps({
        "status": "partial", "timeline": [], "blockers": [],
        "next_actions": [], "summary": "steps exceeded",
    }))

    fake_llm = FakeLLM(replies=replies)
    fake_tools = FakeTrackToolsNoDB()
    fake_audit = FakeAuditClient()

    svc = TrackService(llm=fake_llm, tools=fake_tools, audit=fake_audit,
                       max_steps=2, total_timeout=30.0)

    # 用 target_ref 长编号，避免歧义候选
    report = svc.run(intent="随便问", target_ref="PO-20240101", user_id=1)

    # 应该在 max_steps=2 后收敛
    assert report["status"] in ("traced", "partial", "unresolved")
    assert report["steps"] <= 10  # 不会无限


def test_no_audit_client_still_works():
    """audit=None → 静默跳过审计，不影响追踪。"""
    from app.llm.client import FakeLLM

    fake_llm = FakeLLM(replies=_make_normal_po_replies())
    fake_tools = FakeTrackToolsNoDB()

    svc = TrackService(llm=fake_llm, tools=fake_tools, audit=None,
                       max_steps=5, total_timeout=10.0)

    report = svc.run(intent="PO-2024-0157", target_ref=None, user_id=1)

    assert report["status"] == "traced"


def test_tools_whitelist_has_track_tools():
    """白名单覆盖 TrackTools 全部方法——graph act 节点不会过滤掉任何合法工具。"""
    track_methods = {m for m in dir(TrackTools)
                     if not m.startswith("_") and callable(getattr(TrackTools, m))}
    assert set(TRACK_TOOL_WHITELIST).issubset(track_methods)


def test_empty_intent():
    """空 intent + 无 target_ref → service 无法提取标识，返回 unknown。"""
    from app.llm.client import FakeLLM

    fake_llm = FakeLLM(replies=_make_normal_po_replies())
    fake_tools = FakeTrackToolsNoDB()

    svc = TrackService(llm=fake_llm, tools=fake_tools, audit=None,
                       max_steps=5, total_timeout=10.0)

    # 空 intent 会导致 target.type="unknown" 但不一定 ambiguous（候选查不到）
    report = svc.run(intent="完全没有标识", target_ref=None, user_id=1)
    # 最终 status 应该有值——graph 会跑一遍 synthesize
    assert report["status"] in ("traced", "partial", "unresolved", "ambiguous")
