"""单据录入的只读查询边界。

只读账号只多拿了 md_material / md_warehouse 的 SELECT；这里的 SQL 全部由
确定性代码拼装，不经过 LLM，也不接受外部传入的 SQL 片段。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

import psycopg
from psycopg.rows import dict_row


@dataclass(frozen=True)
class PoLineRef:
    po_line_id: int
    material_id: int
    material_code: str
    material_name: str
    po_qty: Decimal
    received_qty: Decimal
    unit_price: Decimal

    @property
    def remaining(self) -> Decimal:
        return (self.po_qty or Decimal("0")) - (self.received_qty or Decimal("0"))


@dataclass(frozen=True)
class PoRef:
    po_id: int
    po_no: str
    supplier_name: str
    lines: tuple[PoLineRef, ...]


@dataclass(frozen=True)
class WarehouseRef:
    id: int
    code: str
    name: str


@dataclass(frozen=True)
class MaterialCandidate:
    po_line: PoLineRef
    score: float


class EntryLookup(Protocol):
    def find_po(self, po_no: str, dept_ids: list[int] | None) -> PoRef | None: ...
    def warehouses(self) -> list[WarehouseRef]: ...
    def match_material(self, po_id: int, keyword: str, limit: int = 5) -> list[MaterialCandidate]: ...


class DbEntryLookup:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def find_po(self, po_no: str, dept_ids: list[int] | None) -> PoRef | None:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            sql = (
                "SELECT po.id, po.po_no, COALESCE(s.name, '') AS supplier_name "
                "FROM erp.po_order po "
                "LEFT JOIN erp.md_supplier s ON s.id = po.supplier_id "
                "WHERE po.po_no = %s AND po.status = 'APPROVED'"
            )
            args: list[object] = [po_no]
            if dept_ids:
                sql += " AND po.dept_id = ANY(%s)"
                args.append(dept_ids)
            sql += " ORDER BY po.id DESC LIMIT 1"
            head = conn.execute(sql, args).fetchone()
            if head is None:
                return None
            rows = conn.execute(
                "SELECT pl.id AS po_line_id, pl.material_id, m.code AS material_code, "
                "       m.name AS material_name, pl.qty AS po_qty, pl.received_qty, pl.unit_price "
                "FROM erp.po_line pl JOIN erp.md_material m ON m.id = pl.material_id "
                "WHERE pl.po_id = %s ORDER BY pl.id",
                (head["id"],),
            ).fetchall()
            return PoRef(
                po_id=head["id"],
                po_no=head["po_no"],
                supplier_name=head["supplier_name"],
                lines=tuple(_po_line(row) for row in rows),
            )

    def warehouses(self) -> list[WarehouseRef]:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            rows = conn.execute(
                "SELECT id, code, name FROM erp.md_warehouse ORDER BY id"
            ).fetchall()
        return [WarehouseRef(id=r["id"], code=r["code"], name=r["name"]) for r in rows]

    def match_material(self, po_id: int, keyword: str, limit: int = 5) -> list[MaterialCandidate]:
        keyword = (keyword or "").strip()
        if not keyword:
            return []
        limit = max(1, min(limit, 10))
        base = (
            "SELECT pl.id AS po_line_id, pl.material_id, m.code AS material_code, "
            "       m.name AS material_name, pl.qty AS po_qty, pl.received_qty, pl.unit_price, "
            "       GREATEST(public.similarity(m.name, %s), "
            "public.word_similarity(%s, m.name)) AS score "
            "FROM erp.po_line pl JOIN erp.md_material m ON m.id = pl.material_id "
            "WHERE pl.po_id = %s"
        )
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            rows = conn.execute(
                base + " AND (m.name ILIKE %s OR m.code = %s) ORDER BY score DESC LIMIT %s",
                (keyword, keyword, po_id, f"%{keyword}%", keyword, limit),
            ).fetchall()
            if not rows:
                rows = conn.execute(
                    base + " ORDER BY score DESC LIMIT %s",
                    (keyword, keyword, po_id, limit),
                ).fetchall()
        return [MaterialCandidate(po_line=_po_line(r), score=float(r["score"] or 0.0)) for r in rows]


def _po_line(row: dict) -> PoLineRef:
    return PoLineRef(
        po_line_id=row["po_line_id"],
        material_id=row["material_id"],
        material_code=row["material_code"],
        material_name=row["material_name"],
        po_qty=row["po_qty"],
        received_qty=row["received_qty"],
        unit_price=row["unit_price"],
    )
