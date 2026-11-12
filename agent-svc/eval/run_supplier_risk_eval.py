"""供应商风险离线评测。

直接跑确定性判定（assess）与兜底报告（fallback_report），不依赖数据库、
模型和 Java 服务，可在 CI 或本地随时执行。

覆盖：等级/分数阈值、原因文案、建议动作、证据类型、假设数量与可见角色。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.supplier_risk.rules import DEFAULT_ROLES, assess, fallback_report

CASES_PATH = Path(__file__).parent / "supplier_risk_cases.jsonl"


def load_cases() -> list[dict]:
    lines = CASES_PATH.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines
            if line.strip() and not line.lstrip().startswith("#")]


def run_case(case: dict) -> dict:
    metrics = case.get("metrics") or {}
    days = int(case.get("days") or 180)
    assessment = assess(metrics, days)
    report = fallback_report(
        metrics, assessment, case.get("policies") or [], case.get("trigger"))
    return {
        "case_id": case.get("id"),
        "level": assessment.level,
        "score": assessment.score,
        "reasons": assessment.reasons,
        "finding": assessment.finding,
        "action": report.get("suggested_action"),
        "evidence_types": [item.get("type") for item in report.get("evidence") or []],
        "hypotheses": report.get("hypotheses") or [],
        "roles": report.get("visible_to_roles") or [],
    }


def check_case(result: dict, expected: dict) -> list[str]:
    errors: list[str] = []

    if "level" in expected and result["level"] != expected["level"]:
        errors.append(f"level={result['level']}, expected {expected['level']}")
    if "min_score" in expected and result["score"] < expected["min_score"]:
        errors.append(f"score={result['score']}, expected >= {expected['min_score']}")
    if "max_score" in expected and result["score"] > expected["max_score"]:
        errors.append(f"score={result['score']}, expected <= {expected['max_score']}")

    if expected.get("reasons_empty") and result["reasons"]:
        errors.append(f"reasons 应为空，实际 {result['reasons']}")
    for keyword in expected.get("reasons_contain") or []:
        if not any(keyword in reason for reason in result["reasons"]):
            errors.append(f"reasons 缺少关键字：{keyword}")

    for keyword in expected.get("finding_contain") or []:
        if keyword not in result["finding"]:
            errors.append(f"finding 缺少关键字：{keyword}")

    for keyword in expected.get("action_contains") or []:
        if keyword not in (result["action"] or ""):
            errors.append(f"suggested_action 缺少关键字：{keyword}")

    for evidence_type in expected.get("evidence_types_contain") or []:
        if evidence_type not in result["evidence_types"]:
            errors.append(f"evidence 缺少类型：{evidence_type}")

    if "hypotheses_min" in expected and len(result["hypotheses"]) < expected["hypotheses_min"]:
        errors.append(
            f"hypotheses={len(result['hypotheses'])}, "
            f"expected >= {expected['hypotheses_min']}")

    if result["roles"] != list(DEFAULT_ROLES):
        errors.append(f"visible_to_roles={result['roles']}, expected {DEFAULT_ROLES}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", help="只跑指定 case id")
    args = parser.parse_args()

    cases = load_cases()
    if args.case:
        cases = [case for case in cases if case.get("id") == args.case]
    if not cases:
        print("没有匹配的评测场景")
        return 1

    results = []
    for case in cases:
        result = run_case(case)
        errors = check_case(result, case.get("expected") or {})
        results.append({"case": case, "result": result, "errors": errors})

    header = (f"{'case':6} {'level':9} {'score':6} {'reasons':8} "
              f"{'hypo':5} {'evidence':9} {'result':5}")
    print(header)
    print("-" * len(header))
    for item in results:
        result = item["result"]
        errors = item["errors"]
        print(
            f"{result['case_id']:6} "
            f"{result['level']:9} "
            f"{result['score']:<6d} "
            f"{len(result['reasons']):<8d} "
            f"{len(result['hypotheses']):<5d} "
            f"{','.join(result['evidence_types']):9} "
            f"{'PASS' if not errors else 'FAIL':5}")
        for error in errors:
            print(f"       - {error}")

    passed = sum(1 for item in results if not item["errors"])
    total = len(results)
    print()
    print(f"{passed}/{total} passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
