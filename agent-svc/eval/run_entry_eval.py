"""M4 单据录入离线评测。

覆盖确定性链路：FakeLLM 回放模型抽取 → schema 解析 → 物料映射 → 校验分级。
SQL 语义（pg_trgm 匹配、剩余量、权限）由 tests/test_entry_lookup.py 的数据库测试覆盖，
这里不连库，保证 CI 与无 Docker 环境可跑。
"""

from __future__ import annotations

import argparse
import base64
import json
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

from app.entry.lookup import MaterialCandidate, PoLineRef, PoRef, WarehouseRef
from app.entry.service import DraftError, EntryService, ExtractCommand
from app.llm.client import FakeLLM

CASES = Path(__file__).with_name("entry_cases.jsonl")


class FixtureLookup:
    def __init__(self, case: dict) -> None:
        po = case.get("po") or {}
        self._po_no = po.get("po_no")
        self._supplier = po.get("supplier_name", "")
        self._lines = [PoLineRef(
            po_line_id=int(row["po_line_id"]),
            material_id=int(row["material_id"]),
            material_code=row["material_code"],
            material_name=row["material_name"],
            po_qty=Decimal(str(row["po_qty"])),
            received_qty=Decimal(str(row["received_qty"])),
            unit_price=Decimal(str(row["unit_price"])),
        ) for row in po.get("lines", [])]
        self._warehouses = [WarehouseRef(id=int(w["id"]), code=w["code"],
                                         name=w.get("name", ""))
                            for w in case.get("warehouses", [])]

    def find_po(self, po_no: str, dept_ids: list[int] | None) -> PoRef | None:
        if po_no != self._po_no:
            return None
        return PoRef(po_id=1, po_no=self._po_no, supplier_name=self._supplier,
                     lines=tuple(self._lines))

    def warehouses(self) -> list[WarehouseRef]:
        return self._warehouses

    def match_material(self, po_id: int, keyword: str, limit: int = 5) -> list[MaterialCandidate]:
        keyword = (keyword or "").strip().lower()
        if not keyword:
            return []
        hits: list[MaterialCandidate] = []
        for line in self._lines:
            if line.material_code.lower() == keyword:
                score = 1.0
            else:
                score = max(
                    SequenceMatcher(None, keyword, line.material_name.lower()).ratio(),
                    SequenceMatcher(None, keyword, line.material_code.lower()).ratio(),
                )
            if score >= 0.25:
                hits.append(MaterialCandidate(po_line=line, score=round(score, 4)))
        hits.sort(key=lambda c: c.score, reverse=True)
        return hits[:limit]


class _NullAudit:
    def start_run(self, *args, **kwargs) -> None:
        pass

    def tool_call(self, *args, **kwargs) -> None:
        pass

    def finish_run(self, *args, **kwargs) -> None:
        pass


class _FakeErp:
    def __init__(self) -> None:
        self.payloads: list[dict] = []

    def create_action(self, run_id: str, payload: dict) -> int:
        self.payloads.append(payload)
        return 9000 + len(self.payloads)


def run_case(case: dict, live_model=None) -> dict:
    service = EntryService(
        lookup=FixtureLookup(case),
        llm=live_model or FakeLLM([case["llm_reply"]]),
        audit=_NullAudit(),
        erp=_FakeErp(),
        today=date(2026, 11, 10),
    )
    command = ExtractCommand(
        user_id=1,
        file_name="case.txt",
        content_type="text/plain",
        content_b64=base64.b64encode(case["document"].encode("utf-8")).decode("ascii"),
        data_scope="1",
    )
    try:
        return {"ok": True, "result": service.extract(command)}
    except DraftError:
        return {"ok": False, "error": "po_not_found"}
    except Exception as exc:  # 解析失败等
        return {"ok": False, "error": f"extract_invalid: {exc}"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true",
                        help="使用真实模型做抽取（需要配置 LLM）")
    args = parser.parse_args(argv)

    live_model = None
    if args.live:
        from app.config import settings
        from app.llm.client import build_llm
        live_model = build_llm(settings.llm_base_url, settings.llm_api_key,
                               settings.llm_model, settings.llm_timeout_seconds)
        if isinstance(live_model, FakeLLM):
            print("未配置 LLM，无法运行 --live")
            return 1

    cases = [json.loads(line) for line in
             CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    parsed = 0
    po_hit = 0
    line_total = 0
    line_matched = 0
    level_total = 0
    level_matched = 0
    print(f"{'case':6} {'extract':8} {'po':8} {'material':10} {'level':8}")
    for case in cases:
        expect = case["expect"]
        outcome = run_case(case, live_model)
        if not outcome["ok"]:
            err = outcome["error"]
            ok = expect.get("error") == err
            po_hit += int(ok)
            # 预期内失败（如 PO 不存在）说明解析链路按预期收敛，同样计入解析成功率
            parsed += int(ok)
            print(f"{case['id']:6} {err:8} {'ok' if ok else 'FAIL':8} {'-':10} {'-':8}")
            continue

        parsed += 1
        draft = outcome["result"]["draft"]
        po_ok = draft["poNo"] == expect.get("po_no")
        po_hit += int(po_ok)

        actual_lines = draft["lines"]
        expected_lines = expect["lines"]
        material_ok = len(actual_lines) == len(expected_lines) and all(
            actual.get("materialCode") == want.get("material_code")
            for actual, want in zip(actual_lines, expected_lines))
        line_total += len(expected_lines)
        line_matched += sum(
            1 for actual, want in zip(actual_lines, expected_lines)
            if actual.get("materialCode") == want.get("material_code"))

        levels = [line["level"] for line in actual_lines]
        level_ok = levels == expect["levels"]
        level_total += len(expect["levels"])
        level_matched += sum(1 for a, b in zip(levels, expect["levels"]) if a == b)

        print(f"{case['id']:6} {'ok':8} {'ok' if po_ok else 'FAIL':8} "
              f"{'ok' if material_ok else 'FAIL':10} {'ok' if level_ok else 'FAIL':8}")

    total = len(cases)
    print()
    print(f"解析成功率 {parsed}/{total}")
    print(f"PO 命中率 {po_hit}/{total}")
    print(f"物料匹配率 {line_matched}/{line_total}")
    print(f"分级一致率 {level_matched}/{level_total}")
    good = parsed == total and po_hit == total and line_matched == line_total \
        and level_matched == level_total
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
