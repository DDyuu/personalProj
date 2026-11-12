"""供应商风险复核编排：指标 → 确定性判定 → Agent 调查 → 报告落库。"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import date, datetime
from pathlib import Path

import httpx

from app.audit.client import AuditClient
from app.config import settings
from app.kb.client import KbClient
from app.llm.client import build_llm
from app.supplier_risk.graph import build_graph
from app.supplier_risk.repository import SupplierRiskRepository
from app.supplier_risk.rules import (DEFAULT_ROLES, RiskAssessment, assess,
                                    fallback_report)
from app.supplier_risk.tools import SupplierRiskTools

logger = logging.getLogger(__name__)

SKILL_PATH = (Path(__file__).resolve().parents[2]
              / "skills" / "supplier_risk" / "SKILL.md")
RULE_CODE = "S1_SUPPLIER_RISK"
EVENT_TYPE = "supplier.risk.review"


def load_skill_md() -> str:
    try:
        return SKILL_PATH.read_text(encoding="utf-8")
    except OSError:
        logger.warning("supplier risk skill missing: %s", SKILL_PATH)
        return ""


def _event_uuid(supplier_code: str, days: int, event_id: str | None) -> uuid.UUID:
    if event_id:
        seed = f"supplier-risk:event:{event_id}:{supplier_code}"
    else:
        seed = f"supplier-risk:manual:{supplier_code}:{days}:{date.today().isoformat()}"
    return uuid.uuid5(uuid.NAMESPACE_URL, seed)


def _summary(metrics: dict) -> dict:
    return {key: metrics.get(key) for key in (
        "supplierCode", "supplierName", "poCount", "receivedPoCount", "onTimeCount",
        "onTimeRate", "totalAmount", "lateCount", "maxOverdueDays",
        "priceVarCount", "maxPriceDev", "invoiceVarCount", "invoiceExceptionCount",
        "deliverySamples", "priceSamples", "invoiceSamples",
    )}


class SupplierRiskService:
    def __init__(self, repo: SupplierRiskRepository, llm, kb: KbClient,
                 audit: AuditClient, erp_base_url: str, internal_token: str) -> None:
        self._repo = repo
        self._llm = llm
        self._kb = kb
        self._audit = audit
        self._erp = erp_base_url.rstrip("/")
        self._token = internal_token
        self._skill = load_skill_md()

    def list_suppliers(self, days: int = 180, limit: int = 50) -> list[dict]:
        rows = self._repo.list_suppliers(days, limit)
        items = []
        for row in rows:
            assessment = assess(row, days)
            items.append({
                **row,
                "riskScore": assessment.score,
                "riskLevel": assessment.level,
                "riskReasons": assessment.reasons,
                "finding": assessment.finding,
            })
        items.sort(key=lambda item: (-item["riskScore"], -item["maxOverdueDays"]))
        return items

    def review(self, supplier_code: str, days: int = 180, user_id: int = 0,
               event_id: str | None = None,
               trigger: dict | None = None,
               force: bool = False) -> dict:
        days = max(1, min(int(days), 730))
        metrics = self._repo.supplier_metrics(supplier_code, days)
        if metrics is None or not metrics.get("poCount"):
            raise ValueError("该供应商在所选期间内没有采购记录，无法复核")

        assessment = assess(metrics, days)
        report_event_id = _event_uuid(supplier_code, days, event_id)
        existing = self._repo.report_by_event_id(report_event_id)
        if existing is not None and not force:
            return {
                "runId": existing.get("runId"),
                "report": existing,
                "metrics": _summary(metrics),
                "assessment": assessment.__dict__,
                "reused": True,
            }
        if existing is not None:
            # 强制重跑使用新的幂等键，避免被已有报告的唯一约束吞掉
            report_event_id = uuid.uuid4()

        run_id = str(uuid.uuid4())
        mode = "interactive" if user_id else "scheduled"
        self._start(run_id, user_id, mode)
        try:
            tools = SupplierRiskTools(metrics, self._kb)
            graph = build_graph(self._llm, tools, self._skill)
            state = {
                "run_id": run_id,
                "supplier_code": metrics["supplierCode"],
                "period_days": days,
                "metrics": _summary(metrics),
                "assessment": assessment.__dict__,
                "observations": [],
                "tool_calls": [],
                "steps": 0,
            }
            policies = self._prefetch_policies(run_id, user_id, mode)
            result = graph.invoke(state)
            report = result.get("report")
            if not report or result.get("check_errors"):
                report = fallback_report(
                    metrics, assessment, policies, trigger)
            report["visible_to_roles"] = DEFAULT_ROLES

            inserted = self._post_report(run_id, report_event_id, metrics,
                                         assessment, report)
            self._record_tool_calls(run_id, user_id, mode,
                                    result.get("tool_calls") or [])
            self._finish(run_id, "success", mode)
            saved = self._repo.report_by_event_id(report_event_id)
            return {
                "runId": run_id,
                "report": saved or self._report_payload(
                    run_id, report_event_id, metrics, assessment, report),
                "metrics": _summary(metrics),
                "assessment": assessment.__dict__,
                "reused": not inserted,
            }
        except Exception:
            self._finish(run_id, "failed", mode)
            raise

    def list_reports(self, role: str = "admin", limit: int = 20) -> list[dict]:
        return self._repo.list_reports(role, limit)

    def review_high_risk(self, days: int = 180, limit: int = 5,
                         min_level: str = "critical", user_id: int = 0,
                         force: bool = False) -> dict:
        """批量复核高风险供应商；单个失败不阻断其余复核。"""
        levels = {"warn": {"warn", "critical"},
                  "critical": {"critical"}}.get(min_level, {"critical"})
        days = max(1, min(int(days), 730))
        limit = max(1, min(int(limit), 10))
        candidates = [row for row in self.list_suppliers(days, 200)
                      if row.get("riskLevel") in levels][:limit]
        results: list[dict] = []
        for row in candidates:
            code = row["supplierCode"]
            try:
                data = self.review(code, days, user_id=user_id, force=force)
                results.append({
                    "supplierCode": code,
                    "supplierName": row.get("supplierName"),
                    "riskLevel": row.get("riskLevel"),
                    "reused": data.get("reused"),
                    "report": data.get("report"),
                })
            except Exception as exc:  # noqa: BLE001
                logger.warning("批量复核供应商 %s 失败", code, exc_info=True)
                results.append({
                    "supplierCode": code,
                    "supplierName": row.get("supplierName"),
                    "riskLevel": row.get("riskLevel"),
                    "error": str(exc),
                })
        reviewed = sum(1 for item in results if "error" not in item)
        return {"days": days, "minLevel": min_level,
                "count": len(results), "reviewed": reviewed,
                "failed": len(results) - reviewed, "results": results}

    def supplier_by_invoice(self, invoice_no: str) -> str | None:
        return self._repo.supplier_by_invoice(invoice_no)

    def supplier_by_grn(self, grn_no: str) -> str | None:
        return self._repo.supplier_by_grn(grn_no)

    # ---------- 内部 ----------

    def _prefetch_policies(self, run_id: str, user_id: int, mode: str) -> list[dict]:
        started = time.monotonic()
        try:
            data = self._kb.call(run_id, "search_policy", {
                "query": "供应商绩效 交付及时率 价格偏差 逾期处置",
                "top_k": 3,
            })
            policies = data.get("policies") or []
            ok = "error" not in data
        except Exception:
            logger.warning("供应商风险制度预取失败", exc_info=True)
            policies, ok = [], False
        self._audit_call(run_id, user_id, 1, "search_policy",
                         {"query": "供应商绩效 交付及时率 价格偏差 逾期处置"},
                         started, ok, mode)
        return policies

    def _post_report(self, run_id: str, event_id: uuid.UUID, metrics: dict,
                     assessment: RiskAssessment, report: dict) -> bool:
        payload = {
            "runId": run_id,
            "eventId": str(event_id),
            "eventType": EVENT_TYPE,
            "aggregateId": metrics["supplierCode"],
            "ruleCode": RULE_CODE,
            "severity": assessment.level,
            "finding": report.get("finding") or assessment.finding,
            "evidence": json.dumps(report.get("evidence") or [], ensure_ascii=False),
            "hypotheses": json.dumps(report.get("hypotheses") or [], ensure_ascii=False),
            "suggestedAction": report.get("suggested_action"),
            "visibleToRoles": report.get("visible_to_roles") or DEFAULT_ROLES,
        }
        response = httpx.post(
            f"{self._erp}/internal/agent/reports",
            headers={"X-ERP-Internal-Token": self._token},
            json=payload, timeout=10)
        response.raise_for_status()
        return bool(response.json().get("inserted"))

    @staticmethod
    def _report_payload(run_id: str, event_id: uuid.UUID, metrics: dict,
                        assessment: RiskAssessment, report: dict) -> dict:
        return {
            "id": None,
            "runId": run_id,
            "eventId": str(event_id),
            "aggregateId": metrics["supplierCode"],
            "ruleCode": RULE_CODE,
            "severity": assessment.level,
            "finding": report.get("finding") or assessment.finding,
            "evidence": report.get("evidence") or [],
            "hypotheses": report.get("hypotheses") or [],
            "suggestedAction": report.get("suggested_action"),
            "visibleToRoles": report.get("visible_to_roles") or DEFAULT_ROLES,
            "createdAt": datetime.now().isoformat(),
        }

    def _start(self, run_id: str, user_id: int, mode: str) -> None:
        try:
            self._audit.start_run(run_id, user_id, mode=mode)
        except Exception:
            logger.warning("供应商风险审计 start_run 失败", exc_info=True)

    def _finish(self, run_id: str, status: str, mode: str) -> None:
        try:
            self._audit.finish_run(run_id, status)
        except Exception:
            logger.warning("供应商风险审计 finish_run 失败", exc_info=True)

    def _record_tool_calls(self, run_id: str, user_id: int, mode: str,
                           calls: list[dict]) -> None:
        for seq, call in enumerate(calls, start=2):
            try:
                self._audit.tool_call(
                    run_id, user_id, seq, call.get("tool", ""),
                    call.get("args") or {}, 0, bool(call.get("ok")), mode=mode)
            except Exception:
                logger.warning("供应商风险审计 tool_call 失败", exc_info=True)

    def _audit_call(self, run_id: str, user_id: int, seq: int, tool: str,
                    args: dict, started: float, ok: bool, mode: str) -> None:
        try:
            self._audit.tool_call(
                run_id, user_id, seq, tool, args,
                int((time.monotonic() - started) * 1000), ok, mode=mode)
        except Exception:
            logger.warning("供应商风险审计 tool_call 失败", exc_info=True)


_service: SupplierRiskService | None = None


def build_service() -> SupplierRiskService:
    global _service
    if _service is None:
        audit = AuditClient(settings.erp_base_url, settings.erp_internal_token)
        kb = KbClient(settings.svc_base_url, settings.erp_internal_token,
                      audit=None, mode="scheduled")
        _service = SupplierRiskService(
            repo=SupplierRiskRepository(settings.ro_dsn),
            llm=build_llm(settings.llm_base_url, settings.llm_api_key,
                          settings.llm_model, settings.llm_timeout_seconds),
            kb=kb,
            audit=audit,
            erp_base_url=settings.erp_base_url,
            internal_token=settings.erp_internal_token,
        )
    return _service
