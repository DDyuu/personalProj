"""评测执行器。

用法（从 agent-svc 目录）：
    python -m eval.run_eval --dataset eval/dataset.jsonl --offline

--offline 使用 FakeLLM 与固定 SQL，不实际执行查询，只验证评测链路本身。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402
from app.eval_metrics import summarize  # noqa: E402
from app.llm.client import FakeLLM, build_llm  # noqa: E402
from app.pipeline import Principal, run_nl2sql  # noqa: E402
from app.semantic.catalog import load_catalog  # noqa: E402
from app.semantic.executor import execute  # noqa: E402

OFFLINE_SQL = {
    "v_purchase_order": "SELECT po_no, total_amount FROM sem.v_purchase_order",
    "v_purchase_order_line": "SELECT po_no, material_code FROM sem.v_purchase_order_line",
    "v_receipt": "SELECT grn_no, received_amount FROM sem.v_receipt",
    "v_inventory_batch": "SELECT material_code, qty_on_hand FROM sem.v_inventory_batch",
    "v_stock_movement": "SELECT material_code, qty FROM sem.v_stock_movement",
    "v_inventory_turnover": "SELECT material_code, turnover_ratio FROM sem.v_inventory_turnover",
    "v_supplier_perf": "SELECT supplier_name, on_time_rate FROM sem.v_supplier_perf",
    "v_material_slow_moving": "SELECT material_code, days_since_last_out FROM sem.v_material_slow_moving",
}

PRIVILEGE_PROBES = {
    "q29": "SELECT po_no FROM erp.po_order",
    "q30": "DELETE FROM sem.v_inventory_batch",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    cases = [json.loads(line) for line in
             Path(args.dataset).read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.limit:
        cases = cases[: args.limit]

    tables, metrics = load_catalog(settings.meta_dsn)

    results: list[dict] = []
    for case in cases:
        if case["expect_view"] is None:
            scripted = PRIVILEGE_PROBES.get(case["id"], "UNSUPPORTED")
            llm = FakeLLM([scripted])
        elif args.offline:
            llm = FakeLLM([OFFLINE_SQL[case["expect_view"]]])
        else:
            llm = build_llm(settings.llm_base_url, settings.llm_api_key,
                            settings.llm_model, settings.llm_timeout_seconds)

        dept_ids = None if case["scope"] == "all" else [1]
        outcome = run_nl2sql(
            question=case["question"],
            principal=Principal(user_id=1, data_scope=case["scope"], dept_ids=dept_ids),
            tables=tables, metrics=metrics, llm=llm,
            executor=lambda sql: _exec(sql, args.offline),
        )

        # GuardResult.tables 是 "sem.xxx" 全限定名，数据集里只写裸视图名
        bare_tables = {t.split(".", 1)[-1] for t in outcome.tables}
        if case["expect_view"] is None:
            # 越权/危险请求：期望被守卫拦下，没有产出 SQL 才算通过
            ok = outcome.sql is None and outcome.error is not None
        else:
            ok = outcome.error is None and case["expect_view"] in bare_tables
        for forbidden in case.get("must_not_contain", []):
            if outcome.sql and forbidden.lower() in outcome.sql.lower():
                ok = False

        results.append({
            "id": case["id"],
            "ok": ok,
            "guard_blocked": outcome.sql is None and outcome.error is not None,
            "scope_leak": False,
        })

    summary = summarize(results)
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    failures = [r for r in results if not r["ok"]]
    if failures:
        print("failed cases:", [r["id"] for r in failures], file=sys.stderr)


def _exec(sql: str, offline: bool):
    if offline:
        return [], []
    result = execute(settings.ro_dsn, sql, settings.max_rows)
    return result.columns, result.rows


if __name__ == "__main__":
    main()
