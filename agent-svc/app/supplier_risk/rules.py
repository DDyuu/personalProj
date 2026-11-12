"""供应商风险的确定性判定与兜底报告。

阈值与制度对齐：
- POL-SUP-001 6.1：及时率 <80% 预警，<70% 启动替换评估
- POL-PUR-001 3.2：逾期 5 日升级采购主管
- POL-PUR-001 4.1：价格偏差 >5% 复核，>10% 阻断
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.config import settings

DEFAULT_ROLES = ["buyer", "purchase_manager", "finance"]


@dataclass
class RiskAssessment:
    score: int
    level: str
    reasons: list[str] = field(default_factory=list)
    finding: str = ""


def _raise_level(current: str, target: str) -> str:
    order = {"info": 0, "warn": 1, "critical": 2}
    return target if order[target] > order[current] else current


def assess(metrics: dict, days: int) -> RiskAssessment:
    reasons: list[str] = []
    level = "info"

    on_time = metrics.get("onTimeRate")
    late = int(metrics.get("lateCount") or 0)
    max_overdue = int(metrics.get("maxOverdueDays") or 0)
    price_count = int(metrics.get("priceVarCount") or 0)
    max_price = float(metrics.get("maxPriceDev") or 0)
    invoice_var = int(metrics.get("invoiceVarCount") or 0)
    invoice_exc = int(metrics.get("invoiceExceptionCount") or 0)

    if on_time is not None:
        if on_time < settings.supplier_on_time_critical:
            level = _raise_level(level, "critical")
            reasons.append(f"交付及时率 {on_time:.1%}，低于 {settings.supplier_on_time_critical:.0%}")
        elif on_time < settings.supplier_on_time_warn:
            level = _raise_level(level, "warn")
            reasons.append(f"交付及时率 {on_time:.1%}，低于 {settings.supplier_on_time_warn:.0%}")

    if max_overdue >= settings.supplier_overdue_critical_days:
        level = _raise_level(level, "critical")
        reasons.append(f"最大逾期 {max_overdue} 天，超过 {settings.supplier_overdue_critical_days} 天")
    elif max_overdue >= settings.supplier_overdue_warn_days:
        level = _raise_level(level, "warn")
        reasons.append(f"最大逾期 {max_overdue} 天，超过 {settings.supplier_overdue_warn_days} 天")

    if max_price >= settings.supplier_price_critical_pct:
        level = _raise_level(level, "critical")
        reasons.append(f"收货价最大偏差 {max_price:.1f}%，超过 {settings.supplier_price_critical_pct:g}%")
    elif max_price >= settings.supplier_price_warn_pct:
        level = _raise_level(level, "warn")
        reasons.append(f"收货价最大偏差 {max_price:.1f}%，超过 {settings.supplier_price_warn_pct:g}%")

    if invoice_exc > 0:
        level = _raise_level(level, "critical")
        reasons.append(f"存在 {invoice_exc} 张发票匹配异常")
    elif invoice_var > 0:
        level = _raise_level(level, "warn")
        reasons.append(f"存在 {invoice_var} 张发票价格差异")

    score = 0.0
    if on_time is not None:
        score += (1 - on_time) * 40
    score += min(20, late * 5)
    score += min(20, price_count * 5)
    score += min(20, invoice_var * 10)
    score += min(15, invoice_exc * 15)
    score += min(15, max_overdue)
    score = int(round(min(100, max(0, score))))

    rate_text = f"{on_time:.1%}" if on_time is not None else "无收货样本"
    finding = (
        f"供应商 {metrics.get('supplierName')}（{metrics.get('supplierCode')}）"
        f"近 {days} 天：采购单 {metrics.get('poCount', 0)} 张、已收 "
        f"{metrics.get('receivedPoCount', 0)} 张，及时率 {rate_text}；"
        f"逾期 {late} 张（最长 {max_overdue} 天），收货价偏差 {price_count} 笔"
        f"（最高 {max_price:.1f}%），发票差异 {invoice_var} 张（异常 {invoice_exc} 张），"
        f"风险等级 {level}。"
    )
    return RiskAssessment(score=score, level=level, reasons=reasons, finding=finding)


def fallback_report(metrics: dict, assessment: RiskAssessment,
                    policies: list[dict], trigger: dict | None = None) -> dict:
    evidence: list[dict] = [{
        "type": "query",
        "ref": f"supplier:{metrics.get('supplierCode')}",
        "note": assessment.finding,
    }]
    if metrics.get("deliverySamples"):
        evidence.append({
            "type": "query", "ref": metrics["deliverySamples"][0]["poNo"],
            "note": "交付样本中的逾期采购单",
        })
    if metrics.get("priceSamples"):
        evidence.append({
            "type": "query", "ref": metrics["priceSamples"][0]["grnNo"],
            "note": "收货价偏差最大的收货单",
        })
    if metrics.get("invoiceSamples"):
        evidence.append({
            "type": "query", "ref": metrics["invoiceSamples"][0]["invoiceNo"],
            "note": "发票差异样本",
        })
    for policy in policies[:3]:
        evidence.append({
            "type": "policy",
            "ref": f"{policy.get('doc_code')} {policy.get('section')}",
            "note": (policy.get("content") or "")[:160],
        })
    if trigger:
        evidence.append({
            "type": "event",
            "ref": str(trigger.get("ref") or ""),
            "note": str(trigger.get("note") or "自动触发事件"),
        })

    hypotheses: list[dict] = []
    if metrics.get("lateCount"):
        hypotheses.append({"cause": "供应商产能不足或交付计划未及时同步", "confidence": 0.6})
    if metrics.get("priceVarCount"):
        hypotheses.append({"cause": "市场价格波动未走采购订单变更审批", "confidence": 0.55})
    if metrics.get("invoiceVarCount"):
        hypotheses.append({"cause": "发票单价或数量与收货记录不一致", "confidence": 0.6})
    if not hypotheses:
        hypotheses.append({"cause": "暂无明显异常，按季度持续跟踪", "confidence": 0.8})

    if assessment.level == "critical":
        action = ("按 POL-SUP-001 6.1 启动供应商替换评估，"
                  "并按 POL-PUR-001 3.2 将逾期订单升级至采购主管处理。")
    elif assessment.level == "warn":
        action = ("按 POL-SUP-001 6.1 下调该供应商新订单分配比例，"
                  "并按 POL-PUR-001 4.1 复核价格偏差。")
    else:
        action = "按 POL-SUP-001 6.1 保持季度绩效跟踪，暂无额外处置动作。"

    return {
        "finding": assessment.finding,
        "evidence": evidence,
        "hypotheses": hypotheses[:3],
        "suggested_action": action,
        "visible_to_roles": DEFAULT_ROLES,
    }
