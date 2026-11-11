"""编排层测试：FakeLLM 先 finish 再出报告，断言报告落库、审计与案例归档。"""

import json
import uuid
from datetime import datetime, timezone

import pytest

import app.attribution.service as svc
from app.attribution.rules import RuleHit
from app.attribution.service import AttributionService
from app.events.envelope import EventEnvelope

EVENT_ID = "22222222-2222-2222-2222-222222222222"


def make_envelope():
    return EventEnvelope(
        event_id=uuid.UUID(EVENT_ID),
        event_type="erp.grn.posted",
        occurred_at=datetime.now(timezone.utc),
        source="erp-trade", aggregate_id="GRN-2026-001", version=1)


class FakeEngine:
    def __init__(self, hits):
        self._hits = hits

    def evaluate(self, envelope):
        return self._hits


class FakeAudit:
    def __init__(self):
        self.runs = []
        self.calls = []

    def start_run(self, run_id, user_id, mode="interactive"):
        self.runs.append((run_id, mode))

    def tool_call(self, run_id, user_id, seq, tool_name, args,
                  duration_ms, ok, mode="interactive"):
        self.calls.append((seq, tool_name, ok, mode))


class FakeStore:
    def __init__(self):
        self.cases = []

    def save_case(self, run_id, rule_code, finding, suggested_action):
        self.cases.append((rule_code, finding, suggested_action))


THINK_JSON = json.dumps({"tool": "finish", "args": {}, "reason": "规则事实已足够"},
                        ensure_ascii=False)
REPORT_JSON = json.dumps({
    "finding": "GRN-2026-001 收货价较订单价高 12%，触发价格异常",
    "evidence": [{"type": "query", "ref": "v_receipt", "note": "行价格对比"}],
    "hypotheses": [{"cause": "市场涨价未调单", "confidence": 0.7}],
    "suggested_action": "按 POL-PUR-001 4.1 复核",
    "visible_to_roles": ["purchase_manager"],
}, ensure_ascii=False)


class FakeLLM:
    def __init__(self):
        self.calls = []

    def complete(self, prompt):
        self.calls.append(prompt)
        # think 与 synthesize 的提示词用不同片段区分
        return REPORT_JSON if "JSON 结构输出归因报告" in prompt else THINK_JSON


class CapturedPost:
    def __init__(self, status_code=201):
        self.payloads = []
        self._status_code = status_code

    def __call__(self, url, headers=None, json=None, timeout=None):
        self.payloads.append((url, json))

        class Resp:
            status_code = self._status_code

            def raise_for_status(self):
                pass

        return Resp()


def build_service(hits):
    fake_post = CapturedPost()
    audit = FakeAudit()
    store = FakeStore()
    llm = FakeLLM()
    service = AttributionService(
        rule_engine=FakeEngine(hits), llm=llm, tools=None,
        audit=audit, kb_store=store,
        erp_base_url="http://erp.test", internal_token="t")
    return service, fake_post, audit, store, llm


def test_no_hits_is_processed_without_llm():
    service, fake_post, audit, store, llm = build_service([])
    assert service.handle_event(make_envelope()) is True
    assert llm.calls == []
    assert fake_post.payloads == []
    assert store.cases == []


def test_duplicate_hit_skipped(monkeypatch):
    service, fake_post, audit, store, llm = build_service(
        [RuleHit("R2_PRICE", "critical", "GRN-2026-001", "价格异常")])
    monkeypatch.setattr(service, "already_reported",
                        lambda event_id, rule_code, aggregate_id: True)
    assert service.handle_event(make_envelope()) is True
    assert llm.calls == []          # 判重命中不花一次 LLM 调用
    assert fake_post.payloads == []


def test_full_flow_posts_report_and_saves_case(monkeypatch):
    service, fake_post, audit, store, llm = build_service(
        [RuleHit("R2_PRICE", "critical", "GRN-2026-001", "价格异常")])
    monkeypatch.setattr(service, "already_reported",
                        lambda event_id, rule_code, aggregate_id: False)
    monkeypatch.setattr(svc.httpx, "post", fake_post)
    assert service.handle_event(make_envelope()) is True
    url, payload = fake_post.payloads[0]
    assert url.endswith("/internal/agent/reports")
    assert payload["ruleCode"] == "R2_PRICE"
    assert payload["severity"] == "critical"
    assert payload["eventId"] == EVENT_ID
    assert payload["aggregateId"] == "GRN-2026-001"
    assert json.loads(payload["evidence"])[0]["ref"] == "v_receipt"
    assert audit.runs and audit.runs[0][1] == "scheduled"
    assert store.cases and "12%" in store.cases[0][1]


def test_multi_aggregate_hits_post_separate_reports(monkeypatch):
    """库存快照一个事件命中多个物料：每物料一份报告，聚合维度各不相同。"""
    hits = [
        RuleHit("R4_SLOW_MOVING", "warn", "M-0231", "物料 M-0231 呆滞"),
        RuleHit("R4_SLOW_MOVING", "critical", "M-0455", "物料 M-0455 呆滞"),
    ]
    service, fake_post, audit, store, llm = build_service(hits)
    seen = []

    def fake_already(event_id, rule_code, aggregate_id):
        seen.append((event_id, rule_code, aggregate_id))
        return False

    monkeypatch.setattr(service, "already_reported", fake_already)
    monkeypatch.setattr(svc.httpx, "post", fake_post)

    assert service.handle_event(make_envelope()) is True
    assert [p["aggregateId"] for _, p in fake_post.payloads] == ["M-0231", "M-0455"]
    assert {p["eventId"] for _, p in fake_post.payloads} == {EVENT_ID}
    assert seen == [
        (EVENT_ID, "R4_SLOW_MOVING", "M-0231"),
        (EVENT_ID, "R4_SLOW_MOVING", "M-0455"),
    ]
    assert len(store.cases) == 2


def test_failure_reraises_for_requeue(monkeypatch):
    service, fake_post, audit, store, llm = build_service(
        [RuleHit("R2_PRICE", "critical", "GRN-2026-001", "价格异常")])
    monkeypatch.setattr(service, "already_reported",
                        lambda event_id, rule_code, aggregate_id: False)

    def boom(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(svc.httpx, "post", boom)
    with pytest.raises(RuntimeError):
        service.handle_event(make_envelope())
