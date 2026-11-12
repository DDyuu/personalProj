"""供应商风险复核工具集。

数据工具只返回服务层预计算好的指标切片，不接受 SQL；
知识库工具经 KbClient 调 MCP。
"""

from __future__ import annotations

from app.kb.client import KbClient


class SupplierRiskTools:
    def __init__(self, metrics: dict, kb: KbClient) -> None:
        self._metrics = metrics
        self._kb = kb

    def get_supplier_profile(self, run_id: str) -> dict:
        return {
            "supplierCode": self._metrics.get("supplierCode"),
            "supplierName": self._metrics.get("supplierName"),
            "poCount": self._metrics.get("poCount"),
            "receivedPoCount": self._metrics.get("receivedPoCount"),
            "onTimeRate": self._metrics.get("onTimeRate"),
            "lateCount": self._metrics.get("lateCount"),
            "maxOverdueDays": self._metrics.get("maxOverdueDays"),
            "priceVarCount": self._metrics.get("priceVarCount"),
            "maxPriceDev": self._metrics.get("maxPriceDev"),
            "invoiceVarCount": self._metrics.get("invoiceVarCount"),
            "invoiceExceptionCount": self._metrics.get("invoiceExceptionCount"),
            "totalAmount": self._metrics.get("totalAmount"),
        }

    def get_delivery_samples(self, run_id: str) -> dict:
        return {"samples": self._metrics.get("deliverySamples") or []}

    def get_price_samples(self, run_id: str) -> dict:
        return {"samples": self._metrics.get("priceSamples") or []}

    def get_invoice_samples(self, run_id: str) -> dict:
        return {"samples": self._metrics.get("invoiceSamples") or []}

    def search_policy(self, run_id: str, query: str, top_k: int = 4) -> dict:
        return self._kb.call(run_id, "search_policy",
                             {"query": query, "top_k": top_k})

    def search_cases(self, run_id: str, query: str, top_k: int = 3) -> dict:
        return self._kb.call(run_id, "search_cases",
                             {"query": query, "top_k": top_k})


TOOL_SPECS = [
    {"name": "get_supplier_profile",
     "desc": "供应商聚合指标：及时率、逾期、价差、发票差异、采购金额"},
    {"name": "get_delivery_samples", "desc": "最近采购单与收货/逾期样本（≤10）"},
    {"name": "get_price_samples", "desc": "收货价偏差样本（≤10）"},
    {"name": "get_invoice_samples", "desc": "发票差异/异常样本（≤10）"},
    {"name": "search_policy", "desc": "检索制度条款原文"},
    {"name": "search_cases", "desc": "召回相似历史案例"},
]


def tools_prompt() -> str:
    lines = ["可用工具（每步只能调用一个）："]
    for spec in TOOL_SPECS:
        lines.append(f"- {spec['name']}: {spec['desc']}")
    return "\n".join(lines)
