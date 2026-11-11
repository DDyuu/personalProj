import json
from datetime import datetime
from uuid import uuid4

from app.attribution.graph import build_graph
from app.attribution.rules import RuleHit
from app.attribution.tools import AttributionTools
from app.events.envelope import EventEnvelope


class ScriptedLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def complete(self, prompt):
        self.prompts.append(prompt)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


class FakeKb:
    def call(self, run_id, tool, args):
        if tool == "search_policy":
            return {"policies": [{"doc_code": "POL-INV-001", "doc_title": "库存管理制度",
                                  "section": "5.2 呆滞库存管理", "content": "……", "score": 0.9}]}
        return {"cases": []}


class FakeTools(AttributionTools):
    def __init__(self, kb):
        super().__init__("postgresql://nobody:x@127.0.0.1:1/none", kb)

    def query_semantic(self, run_id, view, where="", limit=20):
        return {"columns": ["material_code"], "rows": [{"material_code": "M-0231"}],
                "row_count": 1}


def make_state():
    env = EventEnvelope(uuid4(), "erp.stock.snapshot", datetime.now(),
                        "erp-stock", "M-0231", 1, {})
    hit = RuleHit("R4_SLOW_MOVING", "warn", "M-0231",
                  "物料 M-0231 连续 3 个月零出库，库龄 187 天",
                  {"materialCode": "M-0231", "ageDays": 187},
                  ["warehouse_manager"])
    return {"envelope": env, "rule_hit": hit, "steps": 0}


REPORT = {
    "finding": "物料 M-0231 连续 3 个月零出库，库龄 187 天",
    "evidence": [
        {"type": "query", "ref": "v_inventory_batch", "note": "库龄数据核实"},
        {"type": "policy", "ref": "POL-INV-001 5.2", "note": "呆滞认定标准"},
    ],
    "hypotheses": [
        {"cause": "需求变更导致呆滞", "confidence": 0.6},
        {"cause": "已切换替代料", "confidence": 0.3},
    ],
    "suggested_action": "按 POL-INV-001 5.2 会同需求部门确认后申请报废或转售",
    "visible_to_roles": ["warehouse_manager"],
}


def test_graph_runs_full_loop_and_produces_report():
    llm = ScriptedLLM([
        json.dumps({"tool": "query_semantic",
                    "args": {"view": "sem.v_inventory_batch",
                             "where": "material_code = 'M-0231'"},
                    "reason": "核实库龄"}),
        json.dumps({"tool": "search_policy",
                    "args": {"query": "呆滞库存"}, "reason": "引用制度"}),
        json.dumps({"tool": "finish", "args": {}, "reason": "信息足够"}),
        json.dumps(REPORT),  # synthesize
    ])
    graph = build_graph(llm, FakeTools(FakeKb()), "# 归因技能")
    state = graph.invoke(make_state())

    assert state["steps"] == 3
    assert len(state["tool_calls"]) == 2
    report = state["report"]
    assert report["finding"] == REPORT["finding"]
    assert len(report["evidence"]) == 2
    assert report["suggested_action"] == REPORT["suggested_action"]
    assert report["visible_to_roles"] == ["warehouse_manager"]
    assert state["check_errors"] == []


def test_graph_forces_synthesis_at_max_steps():
    loop_reply = json.dumps({"tool": "query_semantic",
                             "args": {"view": "sem.v_inventory_batch"},
                             "reason": "继续查"})
    llm = ScriptedLLM([loop_reply] * 6 + [json.dumps(REPORT)])
    graph = build_graph(llm, FakeTools(FakeKb()), "# 归因技能")
    state = graph.invoke(make_state())
    assert "report" in state
    assert state["steps"] <= 7


def test_synthesize_falls_back_on_bad_json():
    llm = ScriptedLLM([
        json.dumps({"tool": "finish", "args": {}, "reason": "直接结束"}),
        "not-a-json",        # 第一次合成失败
        "still-not-json",    # 重试仍失败
    ])
    graph = build_graph(llm, FakeTools(FakeKb()), "# 归因技能")
    state = graph.invoke(make_state())
    report = state["report"]
    assert report["finding"] == state["rule_hit"].finding
    assert "待人工复核" in report["hypotheses"][0]["cause"]


def test_self_check_flags_empty_evidence():
    bad_report = dict(REPORT, evidence=[])
    llm = ScriptedLLM([
        json.dumps({"tool": "finish", "args": {}, "reason": "结束"}),
        json.dumps(bad_report),
    ])
    graph = build_graph(llm, FakeTools(FakeKb()), "# 归因技能")
    state = graph.invoke(make_state())
    assert "evidence empty" in state["check_errors"]
