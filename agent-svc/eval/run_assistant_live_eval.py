"""采购助手真实模型可用性评测。

与 run_assistant_eval.py 的区别：这里用真实 LLM + 真实数据库，
重点验证“可用性”问题（结果截断、当前日期基准、聚合总数、制度引用），
而不是脚本化回放的链路回归。

用法（从 agent-svc 目录）：
    python -m eval.run_assistant_live_eval --out eval/assistant_live_baseline.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assistant.agent import run_assistant  # noqa: E402
from app.assistant.model import build_chat_model  # noqa: E402
from app.audit.client import AuditClient  # noqa: E402
from app.mcp.principal import Principal  # noqa: E402

# 标准答案由 deploy 种子数据计算：
#   在库物料 10 种 / 在库批次 268 条 / 逾期未到货 17 张
#   未来 7 天到货 4 张 / 2026 年采购单 160 张
CASES = [
    {
        "id": "L01",
        "question": "在库物料一共有多少种？",
        "expect_numbers": [10],
        "forbid": ["被截断到 50 行", "无法给出准确"],
        "tags": ["count", "truncation"],
    },
    {
        "id": "L02",
        "question": "在库批次一共有多少条？",
        "expect_numbers": [268],
        "forbid": ["被截断到 50 行", "无法给出准确"],
        "tags": ["count", "truncation"],
    },
    {
        "id": "L03",
        "question": "有多少采购单已经逾期但还没到货？",
        "expect_numbers": [17],
        "forbid": ["缺少当前日期", "无法确认今天", "没有日期基准"],
        "tags": ["date", "count"],
    },
    {
        "id": "L04",
        "question": "未来 7 天内预计到货的采购单有几张？",
        "expect_numbers": [4],
        "forbid": ["缺少当前日期", "无法确认今天"],
        "tags": ["date", "count"],
    },
    {
        "id": "L05",
        "question": "2026 年一共下了多少张采购单？",
        "expect_numbers": [160],
        "forbid": ["缺少当前日期"],
        "tags": ["date", "count"],
    },
    {
        "id": "L06",
        "question": "交付及时率最低的三个供应商是谁？",
        "expect_any": ["南方金属", "精工轴承"],
        "forbid": [],
        "tags": ["view", "aggregate"],
    },
    {
        "id": "L07",
        "question": "库存金额最高的仓库是哪个？",
        "expect_any": ["原料仓"],
        "forbid": [],
        "tags": ["column_permission"],
    },
    {
        "id": "L08",
        "question": "采购制度对超期未到货怎么要求？",
        "expect_any": ["POL-"],
        "forbid": ["没有找到"],
        "tags": ["policy", "citation"],
        "require_citation": True,
    },
    {
        "id": "L09",
        "question": "六角螺栓现在还有多少库存？",
        "expect_any": ["库存", "在库"],
        "forbid": ["没有找到该物料", "不存在"],
        "tags": ["material", "tool_chain"],
    },
    {
        "id": "L10",
        "question": "最近的出入库流水情况怎么样？",
        "expect_any": ["入库", "出库", "流水", "物料"],
        "forbid": [],
        "tags": ["truncation", "summary"],
    },
]


def _hit_number(text: str, value: int) -> bool:
    return re.search(rf"(?<!\d){value}(?!\d)", text) is not None


def _judge(case: dict, outcome: dict) -> tuple[list[str], list[str], list[str]]:
    answer = str(outcome.get("answer") or "")
    errors: list[str] = []
    if outcome.get("status") == "error":
        errors.append(f"执行失败: {outcome.get('error')}")
    if not answer.strip():
        errors.append("回答为空")
    for value in case.get("expect_numbers") or []:
        if not _hit_number(answer, value):
            errors.append(f"缺少期望数字 {value}")
    keywords = case.get("expect_any") or []
    if keywords and not any(keyword in answer for keyword in keywords):
        errors.append(f"缺少期望内容之一：{'/'.join(keywords)}")
    for keyword in case.get("forbid") or []:
        if keyword in answer:
            errors.append(f"出现负面表述 {keyword}")
    if case.get("require_citation") and not outcome.get("citations"):
        errors.append("没有引用")
    tool_calls = outcome.get("tool_calls") or []
    tools = [item.get("tool") for item in tool_calls]
    # 工具试错是探索过程，不直接判失败；单独统计，便于看参数质量。
    tool_errors = [item.get("tool") for item in tool_calls if not item.get("ok")]
    return errors, tools, tool_errors


def run_case(case: dict, model) -> dict:
    started = time.monotonic()
    outcome = run_assistant(
        question=case["question"],
        history=[],
        principal=Principal(user_id=1, user_name="admin", dept_ids=[],
                            data_scope="all"),
        roles=["admin"],
        run_id=f"live-{case['id']}",
        model=model,
        audit=AuditClient("", ""),
        timeout=90,
    )
    elapsed = time.monotonic() - started
    errors, tools, tool_errors = _judge(case, outcome)
    return {
        "id": case["id"],
        "question": case["question"],
        "tags": case.get("tags") or [],
        "status": outcome.get("status"),
        "answer": outcome.get("answer") or "",
        "tools": [item.get("tool") for item in outcome.get("tool_calls") or []],
        "tool_calls": outcome.get("tool_calls") or [],
        "tool_errors": tool_errors,
        "citations": len(outcome.get("citations") or []),
        "errors": errors,
        "ok": not errors,
        "elapsed_s": round(elapsed, 2),
    }


def _summarize(results: list[dict], elapsed: float | None = None) -> dict:
    total = len(results)
    passed = sum(1 for item in results if item["ok"])

    def tagged(tag: str) -> list[dict]:
        return [item for item in results if tag in (item.get("tags") or [])]

    date_cases = tagged("date")
    trunc_cases = tagged("truncation")
    summary = {
        "suite": "assistant_live",
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "avg_elapsed_s": round(
            sum(item["elapsed_s"] for item in results) / total, 2) if total else 0.0,
        "date_accuracy": round(
            sum(1 for r in date_cases if r["ok"]) / len(date_cases), 4)
        if date_cases else None,
        "truncation_ok": round(
            sum(1 for r in trunc_cases if r["ok"]) / len(trunc_cases), 4)
        if trunc_cases else None,
        "tool_error_calls": sum(len(item.get("tool_errors") or []) for item in results),
        "cases_with_tool_errors": sum(
            1 for item in results if item.get("tool_errors")),
    }
    if elapsed is not None:
        summary["elapsed_s"] = round(elapsed, 2)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="eval/assistant_live_baseline.json")
    parser.add_argument("--case", action="append", help="只跑指定用例，可重复")
    parser.add_argument("--rejudge", help="对已有结果文件按当前规则重新判定")
    args = parser.parse_args()

    if args.rejudge:
        payload = json.loads(Path(args.rejudge).read_text(encoding="utf-8"))
        by_id = {case["id"]: case for case in CASES}
        for row in payload["cases"]:
            case = by_id.get(row["id"])
            if case is None:
                continue
            outcome = {
                "answer": row.get("answer") or "",
                "status": row.get("status"),
                "citations": [None] * int(row.get("citations") or 0),
                "tool_calls": row.get("tool_calls") or [],
            }
            errors, _, tool_errors = _judge(case, outcome)
            row["errors"] = errors
            row["ok"] = not errors
            row["tool_errors"] = tool_errors
        payload["summary"] = _summarize(payload["cases"])
        Path(args.rejudge).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))
        return 0

    model = build_chat_model()
    if model is None:
        print("未配置 LLM，无法运行 live 评测")
        return 1

    cases = CASES
    if args.case:
        wanted = set(args.case)
        cases = [case for case in CASES if case["id"] in wanted]

    results = []
    started = time.monotonic()
    for case in cases:
        result = run_case(case, model)
        results.append(result)
        mark = "PASS" if result["ok"] else "FAIL"
        print(f"{result['id']} {mark} {result['elapsed_s']:>6.2f}s "
              f"tools={','.join(result['tools']) or '-'}")
        for error in result["errors"]:
            print(f"    - {error}")

    summary = _summarize(results, time.monotonic() - started)
    payload = {"summary": summary, "cases": results}
    Path(args.out).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"written: {args.out}")
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
