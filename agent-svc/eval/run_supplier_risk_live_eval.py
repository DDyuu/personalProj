"""供应商风险真实模型可用性评测。

直接调用生产服务：取真实供应商指标 → 真实 LLM 生成复核报告。
只判断报告是否可用（结论、证据、建议齐全），不校验固定规则路径。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.supplier_risk.service import build_service  # noqa: E402


def main() -> int:
    service = build_service()
    suppliers = service.list_suppliers(days=180, limit=2)

    results = []
    for item in suppliers:
        code = item.get("supplierCode") or item.get("supplier_code")
        name = item.get("supplierName") or item.get("supplier_name")
        started = time.monotonic()
        try:
            outcome = service.review(code, days=180, user_id=1, force=True)
            report = outcome.get("report") or {}
            error = None
        except Exception as exc:  # noqa: BLE001
            report, error = {}, f"{type(exc).__name__}: {exc}"
        elapsed = time.monotonic() - started

        summary = str(report.get("finding") or report.get("summary") or "").strip()
        evidence = report.get("evidence") or []
        hypotheses = report.get("hypotheses") or []
        action = str(report.get("suggestedAction") or
                     report.get("suggested_action") or "").strip()
        errors = []
        if error:
            errors.append(error)
        if not summary:
            errors.append("summary 为空")
        if not evidence:
            errors.append("evidence 为空")
        if not 1 <= len(hypotheses) <= 3:
            errors.append(f"hypotheses={len(hypotheses)}")
        if not action:
            errors.append("suggested_action 为空")

        results.append({
            "supplier": name,
            "code": code,
            "level": report.get("riskLevel") or report.get("risk_level"),
            "summary": summary,
            "evidence": len(evidence),
            "hypotheses": len(hypotheses),
            "ok": not errors,
            "errors": errors,
            "elapsed_s": round(elapsed, 2),
        })
        print(f"{code} {'PASS' if not errors else 'FAIL'} {elapsed:6.2f}s "
              f"evidence={len(evidence)} hypotheses={len(hypotheses)}")
        for item_error in errors:
            print(f"    - {item_error}")

    total = len(results)
    passed = sum(1 for item in results if item["ok"])
    summary = {
        "suite": "supplier_risk_live",
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "avg_elapsed_s": round(sum(r["elapsed_s"] for r in results) / total, 2)
        if total else 0.0,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
