import re
from datetime import date
from decimal import Decimal

from app.entry.lookup import MaterialCandidate, PoLineRef, PoRef, WarehouseRef
from app.entry.schema import ExtractedDoc, ExtractedLine
from app.entry.validate import build_draft

TODAY = date(2026, 11, 11)
SOURCE = {"fileName": "po-2026-0001.pdf"}

PO = PoRef(
    po_id=7,
    po_no="PO-2026-0001",
    supplier_name="华东紧固件",
    lines=(
        PoLineRef(11, 5, "M-001", "六角螺栓 M8", Decimal("100"), Decimal("40"), Decimal("1.20")),
        PoLineRef(12, 6, "M-002", "不锈钢垫片", Decimal("50"), Decimal("0"), Decimal("2.00")),
    ),
)
WAREHOUSES = [WarehouseRef(1, "WH-A", "主仓"), WarehouseRef(2, "WH-B", "备件仓")]


class FixtureLookup:
    def __init__(self, matches: dict[str, list[MaterialCandidate]] | None = None) -> None:
        self._matches = matches or {}
        self.calls: list[tuple[int, str]] = []

    def find_po(self, po_no: str, dept_ids: list[int] | None) -> PoRef | None:
        return PO if po_no == PO.po_no else None

    def warehouses(self) -> list[WarehouseRef]:
        return list(WAREHOUSES)

    def match_material(self, po_id: int, keyword: str, limit: int = 5) -> list[MaterialCandidate]:
        self.calls.append((po_id, keyword))
        return list(self._matches.get(keyword, []))


def doc(*lines: ExtractedLine, receipt_date: str | None = "2026-11-11",
        warehouse_code: str | None = "WH-A") -> ExtractedDoc:
    return ExtractedDoc(
        po_no=PO.po_no,
        receipt_date=receipt_date,
        warehouse_code=warehouse_code,
        lines=list(lines),
    )


def line(name: str = "六角螺栓 M8", qty: str = "10", code: str | None = None,
         price: str | None = "1.20", batch: str | None = "B-1") -> ExtractedLine:
    return ExtractedLine(
        material_name=name,
        qty=Decimal(qty),
        material_code=code,
        unit_price=Decimal(price) if price is not None else None,
        batch_no=batch,
    )


def build(extracted: ExtractedDoc, matches=None):
    hit = {"六角螺栓 M8": [MaterialCandidate(PO.lines[0], 0.95)]}
    return build_draft(
        extracted, PO, WAREHOUSES, FixtureLookup(hit if matches is None else matches),
        SOURCE, TODAY)


def codes(issues: list[dict]) -> set[str]:
    return {issue["code"] for issue in issues}


def test_exact_code_hit_scores_one_and_is_ok() -> None:
    lookup = FixtureLookup()
    draft = build_draft(
        doc(line(name="六角螺栓 M8", code="m-001")), PO, WAREHOUSES, lookup, SOURCE, TODAY)

    drafted = draft.lines[0]
    assert drafted.po_line_id == 11
    assert drafted.material_code == "M-001"
    assert drafted.match_score == 1.0
    assert drafted.level == "ok"
    assert drafted.remaining_qty == Decimal("60")
    assert lookup.calls == []
    assert draft.blockers == 0 and draft.warnings == 0 and draft.ok


def test_fuzzy_name_above_threshold_maps_to_po_line() -> None:
    matches = {"六角螺栓": [MaterialCandidate(PO.lines[0], 0.62)]}
    draft = build(doc(line(name="六角螺栓", code=None)), matches=matches)

    drafted = draft.lines[0]
    assert drafted.po_line_id == 11
    assert drafted.material_id == 5
    assert drafted.match_score == 0.62
    assert drafted.candidates[0]["materialCode"] == "M-001"
    assert drafted.candidates[0]["score"] == 0.62
    assert drafted.level == "ok"


def test_fuzzy_name_below_threshold_blocks_with_candidates() -> None:
    matches = {"螺丝": [MaterialCandidate(PO.lines[0], 0.10)]}
    draft = build(doc(line(name="螺丝", code=None)), matches=matches)

    drafted = draft.lines[0]
    assert drafted.po_line_id is None
    assert drafted.level == "block"
    assert "material_unmatched" in codes(drafted.issues)
    assert drafted.candidates and drafted.candidates[0]["poLineId"] == 11
    assert draft.ok is False and draft.blockers == 1


def test_qty_over_remaining_blocks() -> None:
    draft = build(doc(line(qty="70")))

    drafted = draft.lines[0]
    assert drafted.level == "block"
    assert "qty_over" in codes(drafted.issues)
    assert drafted.remaining_qty == Decimal("60")
    assert draft.blockers == 1


def test_price_deviation_within_ten_percent_warns() -> None:
    draft = build(doc(line(price="1.116")))

    drafted = draft.lines[0]
    assert drafted.level == "warn"
    assert "price_warn" in codes(drafted.issues)
    assert drafted.price_deviation_pct == 7.0
    assert draft.warnings == 1 and draft.blockers == 0


def test_price_deviation_over_ten_percent_marks_red() -> None:
    draft = build(doc(line(price="1.056")))

    drafted = draft.lines[0]
    assert drafted.level == "warn"
    assert "price_red" in codes(drafted.issues)
    assert drafted.price_deviation_pct == 12.0


def test_missing_batch_generates_deterministic_batch_no() -> None:
    draft = build(doc(line(batch=None)))

    drafted = draft.lines[0]
    assert re.fullmatch(r"AUTO-20261111-[0-9a-f]{4}-01", drafted.batch_no or "")
    assert "batch_generated" in codes(drafted.issues)
    assert drafted.level == "ok"


def test_unknown_warehouse_is_header_blocker() -> None:
    draft = build(doc(line(), warehouse_code="WH-Z"))

    assert draft.warehouse_id is None
    assert "warehouse_unknown" in codes(draft.header_issues)
    assert draft.blockers > 0
    assert draft.ok is False


def test_receipt_date_slash_format_is_normalized() -> None:
    draft = build(doc(line(), receipt_date="2026/11/11"))

    assert draft.receipt_date == "2026-11-11"
    assert "date_invalid" not in codes(draft.header_issues)


def test_invalid_receipt_date_blocks_and_falls_back_to_today() -> None:
    draft = build(doc(line(), receipt_date="2026-13-45"))

    assert draft.receipt_date == "2026-11-11"
    assert "date_invalid" in codes(draft.header_issues)
    assert draft.blockers > 0
    assert draft.ok is False
