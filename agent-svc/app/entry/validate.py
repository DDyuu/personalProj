"""把「文档里写了什么」映射成可确认的收货草稿。

这里不调用 LLM，也不信任任何外部主键：物料必须在当前 PO 行内匹配，
数量必须落在剩余量内，仓库必须存在。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.entry.lookup import EntryLookup, MaterialCandidate, PoLineRef, PoRef, WarehouseRef
from app.entry.schema import ExtractedDoc

MATCH_THRESHOLD = 0.25
AMBIGUOUS_GAP = 0.05
PRICE_WARN_PCT = Decimal("5")
PRICE_RED_PCT = Decimal("10")


def _issue(code: str, message: str, severity: str) -> dict:
    return {"code": code, "message": message, "severity": severity}


@dataclass
class DraftLine:
    line_no: int
    material_name: str
    qty: Decimal
    po_line_id: int | None = None
    material_id: int | None = None
    material_code: str | None = None
    unit_price: Decimal | None = None
    batch_no: str | None = None
    po_qty: Decimal | None = None
    received_qty: Decimal | None = None
    remaining_qty: Decimal | None = None
    price_deviation_pct: float | None = None
    match_score: float | None = None
    level: str = "ok"
    issues: list[dict] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "lineNo": self.line_no,
            "poLineId": self.po_line_id,
            "materialId": self.material_id,
            "materialCode": self.material_code,
            "materialName": self.material_name,
            "qty": float(self.qty),
            "unitPrice": _f(self.unit_price),
            "batchNo": self.batch_no,
            "poQty": _f(self.po_qty),
            "receivedQty": _f(self.received_qty),
            "remainingQty": _f(self.remaining_qty),
            "priceDeviationPct": self.price_deviation_pct,
            "matchScore": self.match_score,
            "level": self.level,
            "issues": self.issues,
            "candidates": self.candidates,
        }


@dataclass
class Draft:
    po_no: str
    po_id: int
    supplier_name: str
    receipt_date: str
    warehouse_id: int | None
    warehouse_code: str | None
    warehouse_name: str | None
    source: dict
    lines: list[DraftLine]
    header_issues: list[dict] = field(default_factory=list)
    blockers: int = 0
    warnings: int = 0

    @property
    def ok(self) -> bool:
        return self.blockers == 0

    def as_dict(self) -> dict:
        return {
            "poNo": self.po_no,
            "poId": self.po_id,
            "supplierName": self.supplier_name,
            "receiptDate": self.receipt_date,
            "warehouseId": self.warehouse_id,
            "warehouseCode": self.warehouse_code,
            "warehouseName": self.warehouse_name,
            "source": self.source,
            "lines": [line.as_dict() for line in self.lines],
            "headerIssues": self.header_issues,
            "blockers": self.blockers,
            "warnings": self.warnings,
            "ok": self.ok,
        }


def build_draft(extracted: ExtractedDoc, po: PoRef, warehouses: list[WarehouseRef],
                lookup: EntryLookup, source: dict, today: date | None = None) -> Draft:
    today = today or date.today()
    receipt_date = _norm_date(extracted.receipt_date, today)
    warehouse = _pick_warehouse(extracted.warehouse_code, warehouses)

    header_issues: list[dict] = []
    if receipt_date is None:
        receipt_date = today.isoformat()
        header_issues.append(_issue("date_invalid", "收货日期无法识别，已按今天处理", "block"))
    if warehouse is None:
        header_issues.append(_issue("warehouse_unknown", "仓库编码不存在，请人工选择", "block"))

    doc_hash = _doc_hash(po.po_no, source.get("fileName"))
    lines = [
        _build_line(index, item, po, lookup, receipt_date, doc_hash)
        for index, item in enumerate(extracted.lines, start=1)
    ]

    blockers = len([i for i in header_issues if i["severity"] == "block"])
    blockers += sum(1 for line in lines if line.level == "block")
    warnings = sum(1 for line in lines if line.level == "warn")

    return Draft(
        po_no=po.po_no,
        po_id=po.po_id,
        supplier_name=po.supplier_name,
        receipt_date=receipt_date,
        warehouse_id=warehouse.id if warehouse else None,
        warehouse_code=warehouse.code if warehouse else None,
        warehouse_name=warehouse.name if warehouse else None,
        source=source,
        lines=lines,
        header_issues=header_issues,
        blockers=blockers,
        warnings=warnings,
    )


def _build_line(index: int, extracted, po: PoRef, lookup: EntryLookup,
                receipt_date: str, doc_hash: str) -> DraftLine:
    issues: list[dict] = []
    candidates: list[dict] = []
    line = DraftLine(line_no=index, material_name=extracted.material_name, qty=extracted.qty)

    po_line, score = _match(extracted, po, lookup, candidates, issues)
    if po_line is not None:
        line.po_line_id = po_line.po_line_id
        line.material_id = po_line.material_id
        line.material_code = po_line.material_code
        line.material_name = po_line.material_name
        line.po_qty = po_line.po_qty
        line.received_qty = po_line.received_qty
        line.remaining_qty = po_line.remaining
        line.match_score = score
    else:
        issues.append(_issue("material_unmatched", "未匹配到 PO 行项目，请人工选择", "block"))

    price = extracted.unit_price if extracted.unit_price is not None else (
        po_line.unit_price if po_line else None)
    line.unit_price = price
    if price is None:
        issues.append(_issue("price_missing", "未识别单价，确认时将按 PO 单价写入", "yellow"))
    elif po_line is not None and po_line.unit_price and po_line.unit_price > 0:
        deviation = abs(price - po_line.unit_price) / po_line.unit_price * Decimal("100")
        line.price_deviation_pct = round(float(deviation), 2)
        if deviation > PRICE_RED_PCT:
            issues.append(_issue("price_red", f"单价偏差 {float(deviation):.1f}% 超过 10%", "red"))
        elif deviation > PRICE_WARN_PCT:
            issues.append(_issue("price_warn", f"单价偏差 {float(deviation):.1f}% 超过 5%", "yellow"))

    if line.qty <= 0:
        issues.append(_issue("qty_invalid", "数量必须大于 0", "block"))
    elif po_line is not None and line.qty > po_line.remaining:
        issues.append(_issue(
            "qty_over", f"数量 {line.qty} 超过 PO 剩余量 {po_line.remaining}", "block"))

    batch_no = extracted.batch_no or f"AUTO-{receipt_date.replace('-', '')}-{doc_hash}-{index:02d}"
    if not extracted.batch_no:
        issues.append(_issue("batch_generated", f"未识别批次号，已生成 {batch_no}", "info"))
    line.batch_no = batch_no

    line.candidates = candidates
    line.issues = issues
    line.level = _level(issues)
    return line


def _match(extracted, po: PoRef, lookup: EntryLookup,
           candidates: list[dict], issues: list[dict]) -> tuple[PoLineRef | None, float | None]:
    code = (extracted.material_code or "").strip().lower()
    if code:
        for po_line in po.lines:
            if po_line.material_code.lower() == code:
                return po_line, 1.0

    matches: list[MaterialCandidate] = lookup.match_material(po.po_id, extracted.material_name)
    candidates.extend({
        "poLineId": m.po_line.po_line_id,
        "materialCode": m.po_line.material_code,
        "materialName": m.po_line.material_name,
        "score": round(m.score, 4),
        "remainingQty": float(m.po_line.remaining),
    } for m in matches)

    if not matches or matches[0].score < MATCH_THRESHOLD:
        return None, None
    if len(matches) > 1 and matches[0].score - matches[1].score < AMBIGUOUS_GAP:
        issues.append(_issue("match_ambiguous", "存在相近物料候选，请核对选择", "yellow"))
    return matches[0].po_line, round(matches[0].score, 4)


def _level(issues: list[dict]) -> str:
    if any(i["severity"] == "block" for i in issues):
        return "block"
    if any(i["severity"] in ("yellow", "red") for i in issues):
        return "warn"
    return "ok"


def _pick_warehouse(code: str | None, warehouses: list[WarehouseRef]) -> WarehouseRef | None:
    if not warehouses:
        return None
    if not code:
        return warehouses[0]
    normalized = code.strip().lower()
    return next((w for w in warehouses if w.code.lower() == normalized), None)


def _norm_date(value: str | None, today: date) -> str | None:
    if not value:
        return today.isoformat()
    raw = value.strip().replace("/", "-")
    parts = raw.split("-")
    if len(parts) != 3:
        return None
    try:
        return date(int(parts[0]), int(parts[1]), int(parts[2])).isoformat()
    except ValueError:
        return None


def _doc_hash(po_no: str, file_name: str | None) -> str:
    import hashlib
    seed = f"{po_no}|{file_name or ''}".encode("utf-8")
    return hashlib.sha1(seed).hexdigest()[:4]


def _f(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None
