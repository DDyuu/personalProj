"""业务追踪真实模型可用性评测。

与 run_track_eval.py 的区别：使用真实模型 + 真实数据库，只判断
“是否完成一次可读的追踪报告”，不绑定 fixture 的特定工具路径。

用法（容器内）：
    python /tmp/run_track_live_eval.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402
from app.llm.client import build_llm  # noqa: E402
from app.track.service import TrackService  # noqa: E402
from app.track.tools import TrackTools  # noqa: E402

CASES = [
    {
        "id": "T01",
        "intent": "PO202611090175 卡在哪了",
        "target_ref": "PO202611090175",
    },
    {
        "id": "T02",
        "intent": "GRN-20261112-5 对应哪张采购单，收货进度如何",
        "target_ref": "GRN-20261112-5",
    },
    {
        "id": "T03",
        "intent": "伺服电机 M-0401 为什么库存偏高",
        "target_ref": "M-0401",
    },
]


class NullAudit:
    def start_run(self, *args, **kwargs) -> None:
        pass

    def tool_call(self, *args, **kwargs) -> None:
        pass

    def finish_run(self, *args, **kwargs) -> None:
        pass


def main() -> int:
    llm = build_llm(settings.llm_base_url, settings.llm_api_key,
                    settings.llm_model, settings.llm_timeout_seconds)
    tools = TrackTools(settings.ro_dsn, dept_ids=None)
    service = TrackService(llm=llm, tools=tools, audit=NullAudit(),
                           max_steps=8, total_timeout=120.0)

    results = []
    for case in CASES:
        started = time.monotonic()
        report = service.run(intent=case["intent"],
                             target_ref=case["target_ref"], user_id=1)
        elapsed = time.monotonic() - started
        calls = report.get("tool_call_history") or []
        timeline = report.get("timeline") or []
        summary = str(report.get("summary") or "").strip()
        errors = []
        if report.get("status") not in ("traced", "partial"):
            errors.append(f"status={report.get('status')}")
        if not calls:
            errors.append("没有工具调用")
        if not timeline:
            errors.append("timeline 为空")
        if not summary:
            errors.append("summary 为空")
        results.append({
            "id": case["id"],
            "intent": case["intent"],
            "status": report.get("status"),
            "tools": len(calls),
            "timeline": len(timeline),
            "summary": summary,
            "blockers": len(report.get("blockers") or []),
            "errors": errors,
            "ok": not errors,
            "elapsed_s": round(elapsed, 2),
        })
        print(f"{case['id']} {'PASS' if not errors else 'FAIL'} "
              f"{elapsed:6.2f}s tools={len(calls)} timeline={len(timeline)} "
              f"status={report.get('status')}")
        for error in errors:
            print(f"    - {error}")

    total = len(results)
    passed = sum(1 for item in results if item["ok"])
    summary = {
        "suite": "track_live",
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "avg_elapsed_s": round(sum(r["elapsed_s"] for r in results) / total, 2)
        if total else 0.0,
        "avg_tools": round(sum(r["tools"] for r in results) / total, 2)
        if total else 0.0,
    }
    Path("/tmp/track_live_after.json").write_text(
        json.dumps({"summary": summary, "cases": results},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
