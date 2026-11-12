"""异常巡检编排：事件 → 规则筛 → 归因子图 → 报告落库 → 案例归档。

幂等分两层：落库前用只读账号 SELECT erp.agent_report 判重（省 LLM 调用）；
Java 端 UNIQUE(event_id, rule_code, aggregate_id) ON CONFLICT DO NOTHING 兜底。
唯一键必须带聚合维度：同一库存快照事件会对多个物料各产出一份同规则报告。
报告写通道只有 Java，Python 侧只 POST 内部接口。
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import httpx
import psycopg

from app.audit.client import AuditClient
from app.config import settings
from app.events.envelope import EventEnvelope
from app.kb.client import KbClient
from app.attribution.graph import build_graph
from app.attribution.rules import RuleEngine, RuleHit
from app.attribution.tools import AttributionTools

log = logging.getLogger(__name__)

SKILL_PATH = Path(__file__).resolve().parents[2] / "skills" / "stock_attribution" / "SKILL.md"

FINANCE_ROLE = "finance"
INVOICE_RULE_CODES = frozenset({"invoice_exception", "invoice_variance"})


def load_skill_md() -> str:
    try:
        return SKILL_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""  # 技能包缺失时降级为无上下文归因，不阻断巡检


class AttributionService:
    def __init__(self, rule_engine: RuleEngine, llm, tools: AttributionTools,
                 audit: AuditClient, kb_store, erp_base_url: str,
                 internal_token: str) -> None:
        self._engine = rule_engine
        self._llm = llm
        self._tools = tools
        self._audit = audit
        self._kb_store = kb_store
        self._erp = erp_base_url.rstrip("/")
        self._token = internal_token
        self._graph = build_graph(llm, tools, load_skill_md())

    def handle_event(self, envelope: EventEnvelope) -> bool:
        hits = self._engine.evaluate(envelope)
        if not hits:
            return True  # 无命中也算处理完成（ack）
        run_id = str(envelope.event_id)
        self._start_run(run_id)
        try:
            for hit in hits:
                try:
                    self._process_hit(run_id, envelope, hit)
                except Exception:
                    # 单个命中失败：抛出让 make_handler requeue，
                    # 重投时已落库的命中会被 already_reported 跳过。
                    log.exception("attribution failed for %s/%s",
                                  envelope.event_id, hit.rule_code)
                    raise
        except Exception:
            self._finish_run(run_id, "failed")
            raise
        self._finish_run(run_id, "success")
        return True

    def _start_run(self, run_id: str) -> None:
        try:
            self._audit.start_run(run_id, 0, mode="scheduled")
        except Exception:
            log.warning("audit start_run failed for %s", run_id)  # 审计尽力而为

    def _finish_run(self, run_id: str, status: str) -> None:
        try:
            self._audit.finish_run(run_id, status)
        except Exception:
            log.warning("audit finish_run failed for %s", run_id)

    def already_reported(self, event_id: str, rule_code: str,
                         aggregate_id: str) -> bool:
        try:
            with psycopg.connect(settings.ro_dsn) as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM erp.agent_report "
                    "WHERE event_id = %s AND rule_code = %s AND aggregate_id = %s "
                    "LIMIT 1",
                    (event_id, rule_code, aggregate_id))
                return cur.fetchone() is not None
        except psycopg.Error:
            return False  # 判重不可用不阻断，Java UNIQUE 兜底

    def _process_hit(self, run_id: str, envelope: EventEnvelope,
                     hit: RuleHit) -> None:
        if self.already_reported(str(envelope.event_id), hit.rule_code,
                                 hit.aggregate_id):
            return
        started = time.monotonic()
        state = self._graph.invoke({"envelope": envelope, "rule_hit": hit})
        report = state.get("report") or {}
        report.setdefault("visible_to_roles", hit.visible_to_roles)
        if hit.rule_code in INVOICE_RULE_CODES:
            # 发票结论必须对财务可见，模型自带的角色列表可能漏掉 finance。
            roles = list(report.get("visible_to_roles") or [])
            if FINANCE_ROLE not in roles:
                roles.append(FINANCE_ROLE)
            report["visible_to_roles"] = roles
        self._post_report(run_id, envelope, hit, report)
        # 审计是尽力而为：抛异常会让事件重投，而重投已被 already_reported 跳过，
        # 报告已落库却再也补不上审计记录。
        try:
            for seq, call in enumerate(state.get("tool_calls", []), start=1):
                self._audit.tool_call(run_id, 0, seq, call["tool"],
                                      call.get("args", {}), 0, bool(call.get("ok")),
                                      mode="scheduled")
        except Exception:
            log.warning("audit tool_call failed for %s", run_id, exc_info=True)
        self._kb_store.save_case(run_id, hit.rule_code,
                                 str(report.get("finding") or hit.finding),
                                 report.get("suggested_action"))
        log.info("attribution done rule=%s event=%s aggregate=%s in %dms",
                 hit.rule_code, envelope.event_id, hit.aggregate_id,
                 int((time.monotonic() - started) * 1000))

    def _post_report(self, run_id: str, envelope: EventEnvelope,
                     hit: RuleHit, report: dict) -> None:
        payload = {
            "runId": run_id,
            "eventId": str(envelope.event_id),
            "eventType": envelope.event_type,
            # R4/R5 的聚合维度是物料，不能用事件级 aggregateId（每日快照日期），
            # 否则同规则多物料会在唯一键上互相覆盖。
            "aggregateId": hit.aggregate_id,
            "ruleCode": hit.rule_code,
            "severity": hit.severity,
            "finding": report.get("finding") or hit.finding,
            "evidence": json.dumps(report.get("evidence") or [], ensure_ascii=False),
            "hypotheses": json.dumps(report.get("hypotheses") or [], ensure_ascii=False),
            "suggestedAction": report.get("suggested_action"),
            "visibleToRoles": report.get("visible_to_roles") or hit.visible_to_roles,
        }
        resp = httpx.post(
            f"{self._erp}/internal/agent/reports",
            headers={"X-ERP-Internal-Token": self._token},
            json=payload, timeout=10)
        resp.raise_for_status()


_service: AttributionService | None = None


def build_service() -> AttributionService:
    from app.kb.bootstrap import knowledge_store
    from app.llm.client import build_llm

    llm = build_llm(settings.llm_base_url, settings.llm_api_key,
                    settings.llm_model, settings.llm_timeout_seconds)
    audit = AuditClient(settings.erp_base_url, settings.erp_internal_token)
    kb = KbClient(settings.svc_base_url, settings.erp_internal_token, audit)
    return AttributionService(
        rule_engine=RuleEngine(settings.ro_dsn),
        llm=llm,
        tools=AttributionTools(settings.ro_dsn, kb),
        audit=audit,
        kb_store=knowledge_store(),
        erp_base_url=settings.erp_base_url,
        internal_token=settings.erp_internal_token)


def get_service() -> AttributionService:
    global _service
    if _service is None:
        _service = build_service()
    return _service


def handle_event(envelope: EventEnvelope) -> bool:
    return get_service().handle_event(envelope)
