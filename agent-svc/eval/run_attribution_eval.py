"""归因评测：逐条跑子图，比对预期关键字与结构约束。

规则命中正确性由 tests/test_rules.py 覆盖；本脚本评测解释质量。
FakeLLM 模式验证链路与结构；--strict（需真实 LLM 与数据库）验证制度引用与证据类型。

用法（agent-svc 目录下）：
  python -m eval.run_attribution_eval              # 全量
  python -m eval.run_attribution_eval --case E03   # 单条
  python -m eval.run_attribution_eval --strict     # 需 LLM_API_KEY 与数据库
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psycopg

from app.attribution.graph import build_graph
from app.attribution.rules import RuleHit
from app.attribution.service import load_skill_md
from app.config import settings
from app.events.envelope import EventEnvelope
from app.llm.client import FakeLLM, build_llm

DATASET = Path(__file__).parent / "attribution_dataset.jsonl"
POLICY_REF = re.compile(r"POL-[A-Z]{3}-\d{3}")


def load_cases(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines
            if line.strip() and not line.lstrip().startswith("#")]


def make_envelope(case: dict) -> EventEnvelope:
    return EventEnvelope(
        event_id=uuid.uuid5(uuid.NAMESPACE_URL, f"eval/{case['case_id']}"),
        event_type="eval",
        occurred_at=datetime.now(timezone.utc),
        source="eval",
        aggregate_id=case["aggregate_id"],
        version=1,
    )


def make_tools():
    """评测进程内直连 kb 检索——目标是归因质量，不走 MCP 传输。"""
    from app.attribution.tools import AttributionTools
    from app.kb.bootstrap import knowledge_store

    store = knowledge_store()

    class DirectKb:
        def call(self, run_id, tool, args):
            if tool == "search_policy":
                refs = store.search_policy(args["query"], args.get("top_k", 4))
                return {"policies": [vars(r) for r in refs]}
            if tool == "search_cases":
                refs = store.search_cases(args["query"], args.get("top_k", 3))
                return {"cases": [vars(r) for r in refs]}
            return {"error": f"unknown tool: {tool}"}

    return AttributionTools(settings.ro_dsn, DirectKb())


def check_case(case: dict, graph, strict: bool = False) -> dict:
    hit = RuleHit(case["rule_code"], case["severity"], case["aggregate_id"],
                  case["finding"], case.get("context", {}),
                  case.get("visible_to_roles", []))
    state = graph.invoke({"envelope": make_envelope(case), "rule_hit": hit})
    report = state.get("report") or {}
    errors: list[str] = list(state.get("check_errors") or [])
    finding = str(report.get("finding") or "")
    keywords = case.get("expected_keywords", [])
    matched = [kw for kw in keywords if kw in finding]
    for kw in keywords:
        if kw not in finding:
            errors.append(f"finding 缺少关键字: {kw}")
    evidence = report.get("evidence") or []
    if not evidence:
        errors.append("evidence 为空")
    hyps = report.get("hypotheses") or []
    if not 1 <= len(hyps) <= 3:
        errors.append("hypotheses 数量非法")
    # require_* 是 --strict 档位的额外约束：FakeLLM 兜底报告不含制度引用
    if strict and not errors and case.get("require_policy_ref"):
        if not POLICY_REF.search(str(report.get("suggested_action") or "")):
            errors.append("suggested_action 未引用制度条款编号")
    if strict and not errors and case.get("require_policy_evidence"):
        if not any(e.get("type") == "policy" for e in evidence):
            errors.append("evidence 缺少 policy 类证据")
    return {
        "case_id": case["case_id"],
        "rule_code": case["rule_code"],
        "ok": not errors,
        "errors": errors,
        "keyword_hits": len(matched),
        "keyword_total": len(keywords),
        "evidence_ok": bool(evidence),
        "hypotheses_ok": 1 <= len(hyps) <= 3,
    }


def ensure_db() -> None:
    """--strict 需要库内 sem 视图与 kb 种子，缺库时直接给出提示而不是逐条失败。"""
    try:
        with psycopg.connect(settings.ro_dsn, connect_timeout=3):
            pass
    except psycopg.Error as exc:
        sys.exit(f"--strict 需要数据库在线（{settings.db_host}:{settings.db_port}）：{exc}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", help="只跑指定 case_id")
    parser.add_argument("--strict", action="store_true",
                        help="校验制度引用与 policy 证据（需真实 LLM 与数据库）")
    args = parser.parse_args()

    cases = load_cases(DATASET)
    if args.case:
        cases = [c for c in cases if c["case_id"] == args.case]
    if not cases:
        sys.exit("没有匹配的评测场景")

    llm = build_llm(settings.llm_base_url, settings.llm_api_key,
                    settings.llm_model, settings.llm_timeout_seconds)
    if isinstance(llm, FakeLLM):
        print("[warn] 未配置 LLM，使用 FakeLLM：仅验证链路与结构，不评解释质量")
        if args.strict:
            print("[warn] --strict 需要真实 LLM_API_KEY，制度引用/证据类型断言将失败")
    if args.strict:
        ensure_db()

    graph = build_graph(llm, make_tools() if args.strict else None, load_skill_md())

    results = [check_case(case, graph, strict=args.strict) for case in cases]
    for result in results:
        print(f"[{'PASS' if result['ok'] else 'FAIL'}] "
              f"{result['case_id']} {result['rule_code']}")
        for err in result["errors"]:
            print(f"       - {err}")

    passed = sum(1 for r in results if r["ok"])
    kw_hits = sum(r["keyword_hits"] for r in results)
    kw_total = sum(r["keyword_total"] for r in results)
    print(f"\n{passed}/{len(results)} passed")
    print(f"关键字命中率: {kw_hits}/{kw_total}")
    print(f"evidence 完整率: {sum(r['evidence_ok'] for r in results)}/{len(results)}")
    print(f"hypotheses 合法率: {sum(r['hypotheses_ok'] for r in results)}/{len(results)}")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
