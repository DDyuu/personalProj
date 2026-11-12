"""供应商风险复核图状态。"""

from __future__ import annotations

from typing import TypedDict


class SupplierRiskState(TypedDict, total=False):
    run_id: str
    supplier_code: str
    period_days: int
    metrics: dict
    assessment: dict
    observations: list[str]
    tool_calls: list[dict]
    steps: int
    action: dict
    report: dict
    check_errors: list[str]
