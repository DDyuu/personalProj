"""单据抽取的数据模型与 JSON 解析。模型只描述文档内容，不包含任何 PO 主键。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from app.llm.client import strip_fence


class ExtractionError(ValueError):
    """模型输出无法解析为合法抽取结果。"""


@dataclass
class ExtractedLine:
    material_name: str
    qty: Decimal
    material_code: str | None = None
    unit_price: Decimal | None = None
    batch_no: str | None = None


@dataclass
class ExtractedDoc:
    po_no: str
    receipt_date: str | None = None
    warehouse_code: str | None = None
    lines: list[ExtractedLine] = field(default_factory=list)


def _dec(value, field_name: str, required: bool) -> Decimal | None:
    if value is None or value == "":
        if required:
            raise ExtractionError(f"{field_name} 缺失")
        return None
    try:
        return Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError) as exc:
        raise ExtractionError(f"{field_name} 不是合法数字: {value}") from exc


def parse_extraction(raw: str) -> ExtractedDoc:
    try:
        data = json.loads(strip_fence(raw))
    except json.JSONDecodeError as exc:
        raise ExtractionError(f"输出不是合法 JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ExtractionError("输出必须是 JSON 对象")

    po_no = str(data.get("po_no") or "").strip()
    if not po_no:
        raise ExtractionError("po_no 缺失")

    raw_lines = data.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        raise ExtractionError("lines 必须是非空数组")

    lines: list[ExtractedLine] = []
    for index, item in enumerate(raw_lines, start=1):
        if not isinstance(item, dict):
            raise ExtractionError(f"第 {index} 行不是对象")
        name = str(item.get("material_name") or "").strip()
        if not name:
            raise ExtractionError(f"第 {index} 行缺少 material_name")
        qty = _dec(item.get("qty"), f"第 {index} 行 qty", required=True)
        if qty is None or qty <= 0:
            raise ExtractionError(f"第 {index} 行 qty 必须大于 0")
        lines.append(ExtractedLine(
            material_name=name,
            qty=qty,
            material_code=(str(item["material_code"]).strip()
                           if item.get("material_code") not in (None, "") else None),
            unit_price=_dec(item.get("unit_price"), f"第 {index} 行 unit_price", required=False),
            batch_no=(str(item["batch_no"]).strip()
                      if item.get("batch_no") not in (None, "", "-") else None),
        ))

    return ExtractedDoc(
        po_no=po_no,
        receipt_date=(str(data["receipt_date"]).strip()
                      if data.get("receipt_date") not in (None, "") else None),
        warehouse_code=(str(data["warehouse_code"]).strip()
                        if data.get("warehouse_code") not in (None, "") else None),
        lines=lines,
    )


@dataclass
class PartialLine:
    material_name: str = ""
    qty: Decimal | None = None
    material_code: str | None = None
    unit_price: Decimal | None = None
    batch_no: str | None = None


@dataclass
class PartialExtraction:
    """宽松抽取结果：允许缺字段，由对话逐项补全。"""

    po_no: str = ""
    receipt_date: str | None = None
    warehouse_code: str | None = None
    lines: list[PartialLine] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    raw: str = ""


def _partial_dec(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def parse_extraction_partial(raw: str) -> PartialExtraction:
    """解析模型输出，缺字段只记录错误码，不抛异常。"""
    try:
        data = json.loads(strip_fence(raw))
    except json.JSONDecodeError as exc:
        raise ExtractionError(f"输出不是合法 JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ExtractionError("输出必须是 JSON 对象")

    errors: list[str] = []
    po_no = str(data.get("po_no") or "").strip()
    if not po_no:
        errors.append("po_no_missing")

    raw_lines = data.get("lines")
    lines: list[PartialLine] = []
    if not isinstance(raw_lines, list) or not raw_lines:
        errors.append("lines_empty")
    else:
        for index, item in enumerate(raw_lines, start=1):
            if not isinstance(item, dict):
                errors.append(f"line_{index}_invalid")
                continue
            name = str(item.get("material_name") or "").strip()
            qty = _partial_dec(item.get("qty"))
            if not name and qty is None:
                errors.append(f"line_{index}_empty")
                continue
            if not name:
                errors.append(f"line_{index}_name_missing")
            if qty is None:
                errors.append(f"line_{index}_qty_missing")
            elif qty <= 0:
                errors.append(f"line_{index}_qty_invalid")
                qty = None
            lines.append(PartialLine(
                material_name=name,
                qty=qty,
                material_code=(str(item["material_code"]).strip()
                               if item.get("material_code") not in (None, "") else None),
                unit_price=_partial_dec(item.get("unit_price")),
                batch_no=(str(item["batch_no"]).strip()
                          if item.get("batch_no") not in (None, "", "-") else None),
            ))

    return PartialExtraction(
        po_no=po_no,
        receipt_date=(str(data["receipt_date"]).strip()
                      if data.get("receipt_date") not in (None, "") else None),
        warehouse_code=(str(data["warehouse_code"]).strip()
                        if data.get("warehouse_code") not in (None, "") else None),
        lines=lines,
        errors=errors,
        raw=raw,
    )
