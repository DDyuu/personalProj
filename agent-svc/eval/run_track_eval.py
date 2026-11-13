"""追踪场景离线评测。

FixtureTrackTools 用预置 fixture 数据替代真实 DB 查询；
FakeLLM 按顺序回放预置 JSON 回复；
保证 CI 与无 Docker 环境可跑。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.llm.client import FakeLLM
from app.track.tools import TrackTools

CASES_PATH = Path(__file__).parent / "track_cases.jsonl"


class _NullAudit:
    """静默审计——TrackService 注入它避免 None 判断。"""

    def start_run(self, *args, **kwargs) -> None:
        pass

    def finish_run(self, *args, **kwargs) -> None:
        pass

    def tool_call(self, *args, **kwargs) -> None:
        pass


class FixtureTrackTools(TrackTools):
    """用 fixture dict 预置所有方法的返回值，不走真实 DB。

    fixture 结构：
    {
        "query_semantic": {"rows": [...], "row_count": N, "columns": [...]},
        "get_purchase_order": {"rows": [...], "found": bool},
        "get_grn": {"rows": [...], "found": bool},
        "get_inventory_batches": {"rows": [...], "found": bool},
        "get_stock_movement": {"rows": [...], "row_count": N},
        "match_material": {"rows": [...], "row_count": N},
    }
    缺失的方法回退到空 rows / 错误。
    """

    def __init__(self, fixture: dict) -> None:
        # 不调 super().__init__——不需要 DSN/audit
        self._fixture = fixture or {}

    # ---------- TrackTools 方法覆盖 ----------

    def query_semantic(self, run_id: str, view: str,
                       filters=None, columns=None, limit=100) -> dict:
        return dict(self._fixture.get("query_semantic")
                    or {"rows": [], "row_count": 0, "columns": []})

    def get_purchase_order(self, run_id: str, po_no: str) -> dict:
        data = self._fixture.get("get_purchase_order") \
            or {"rows": [], "found": False}
        result = dict(data)
        result.setdefault("row_count", len(result.get("rows") or []))
        result.setdefault("columns",
                          list((result.get("rows") or [{}])[0].keys())
                          if result.get("rows") else [])
        return result

    def get_grn(self, run_id: str, grn_no: str) -> dict:
        data = self._fixture.get("get_grn") \
            or {"rows": [], "found": False}
        result = dict(data)
        result.setdefault("row_count", len(result.get("rows") or []))
        result.setdefault("columns",
                          list((result.get("rows") or [{}])[0].keys())
                          if result.get("rows") else [])
        return result

    def get_inventory_batches(self, run_id: str, material_code: str) -> dict:
        data = self._fixture.get("get_inventory_batches") \
            or {"rows": [], "found": False}
        result = dict(data)
        result.setdefault("row_count", len(result.get("rows") or []))
        result.setdefault("columns",
                          list((result.get("rows") or [{}])[0].keys())
                          if result.get("rows") else [])
        return result

    def get_stock_movement(self, run_id: str, material_code: str, days=30) -> dict:
        return dict(self._fixture.get("get_stock_movement")
                    or {"rows": [], "row_count": 0})

    def match_material(self, run_id: str, keyword: str, po_no=None) -> dict:
        return dict(self._fixture.get("match_material")
                    or {"rows": [], "row_count": 0})


def load_cases() -> list[dict]:
    lines = CASES_PATH.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines
            if line.strip() and not line.lstrip().startswith("#")]


def run_case(case: dict, live_model=None) -> dict:
    """执行单个评测场景，返回观测结果。"""
    from app.track.service import TrackService

    fixture = case.get("fixture_tools") or {}
    fake_llm = live_model or FakeLLM(replies=case.get("fake_llm_replies") or [])

    if live_model:
        from app.config import settings
        from app.track.tools import TrackTools
        tools = TrackTools(settings.ro_dsn, dept_ids=None)
        timeout = 120.0
    else:
        tools = FixtureTrackTools(fixture)
        timeout = 5.0  # 离线给短超时

    service = TrackService(
        llm=fake_llm,
        tools=tools,
        audit=_NullAudit(),
        max_steps=case.get("max_steps", 10),
        total_timeout=timeout,
    )

    report = service.run(
        intent=case.get("intent", ""),
        target_ref=case.get("target_ref"),
        user_id=case.get("user_id"),
    )

    tool_calls = report.get("tool_call_history") or []
    parallel_tools = len(tool_calls)
    # 识别并行调用：同一 step 有多个不同 tool
    steps_seen: dict[int, list[str]] = {}
    for tc in tool_calls:
        step = tc.get("step", -1)
        steps_seen.setdefault(step, []).append(tc.get("tool", ""))
    parallel_groups = sum(1 for tools in steps_seen.values() if len(tools) > 1)

    return {
        "case_id": case.get("id"),
        "status": report.get("status"),
        "parallel_tools_observed": parallel_tools,
        "parallel_groups": parallel_groups,
        "timeline_nonempty": bool(report.get("timeline")),
        "blockers_nonempty": bool(report.get("blockers")),
        "next_actions_nonempty": bool(report.get("next_actions")),
        "tool_call_history_nonempty": bool(tool_calls),
        "candidates_count": len(report.get("candidates") or []),
        "report": report,
    }


def check_case(result: dict, expected: dict) -> list[str]:
    """比对实际结果与预期，返回错误列表（空则 PASS）。"""
    errors: list[str] = []
    case_id = result["case_id"]

    # status
    one_of = expected.get("status_one_of")
    if one_of and result["status"] not in one_of:
        errors.append(f"status={result['status']}, expected one of {one_of}")

    # 并行工具识别
    if "parallel_tools_gte" in expected:
        want = expected["parallel_tools_gte"]
        if result["parallel_tools_observed"] < want:
            errors.append(
                f"parallel_tools_observed={result['parallel_tools_observed']}, "
                f"expected >= {want}")

    if "parallel_tools_eq" in expected:
        want = expected["parallel_tools_eq"]
        if result["parallel_tools_observed"] != want:
            errors.append(
                f"parallel_tools_observed={result['parallel_tools_observed']}, "
                f"expected == {want}")

    # 报告完整性
    if expected.get("timeline_nonempty") and not result["timeline_nonempty"]:
        errors.append("timeline 为空")
    if expected.get("blockers_nonempty") and not result["blockers_nonempty"]:
        errors.append("blockers 为空")
    if expected.get("next_actions_nonempty") and not result["next_actions_nonempty"]:
        errors.append("next_actions 为空")
    if expected.get("tool_call_history_nonempty") and not result["tool_call_history_nonempty"]:
        errors.append("tool_call_history 为空")

    # 歧义场景特有断言
    if expected.get("candidates_gte"):
        want = expected["candidates_gte"]
        if result["candidates_count"] < want:
            errors.append(
                f"candidates_count={result['candidates_count']}, expected >= {want}")
    if expected.get("no_graph_invocation") and result["tool_call_history_nonempty"]:
        errors.append("歧义场景不应启动子图，但 tool_call_history 非空")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", help="只跑指定 case id")
    parser.add_argument("--live", action="store_true",
                        help="使用真实模型做规划（需要配置 LLM）")
    args = parser.parse_args()

    live_model = None
    if args.live:
        from app.config import settings
        from app.llm.client import build_llm
        live_model = build_llm(settings.llm_base_url, settings.llm_api_key,
                               settings.llm_model, settings.llm_timeout_seconds)
        if isinstance(live_model, FakeLLM):
            print("未配置 LLM，无法运行 --live")
            return 1

    cases = load_cases()
    if args.case:
        cases = [c for c in cases if c.get("id") == args.case]
    if not cases:
        print("没有匹配的评测场景")
        return 1

    results = []
    for case in cases:
        result = run_case(case, live_model)
        errors = check_case(result, case.get("expected") or {})
        results.append({"case": case, "result": result, "errors": errors})

    # 输出表格
    header = f"{'case':6} {'status':12} {'tools':7} {'timeline':9} {'blockers':9} {'actions':8} {'result':5}"
    print(header)
    print("-" * len(header))
    for item in results:
        r = item["result"]
        e = item["errors"]
        ok = not e
        print(
            f"{r['case_id']:6} "
            f"{r['status']:12} "
            f"{r['parallel_tools_observed']:7d} "
            f"{'Y' if r['timeline_nonempty'] else '-':9} "
            f"{'Y' if r['blockers_nonempty'] else '-':9} "
            f"{'Y' if r['next_actions_nonempty'] else '-':8} "
            f"{'PASS' if ok else 'FAIL':5}")
        for err in e:
            print(f"       - {err}")

    passed = sum(1 for r in results if not r["errors"])
    total = len(results)
    print()
    print(f"{passed}/{total} passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
