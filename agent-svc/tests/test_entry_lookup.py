import os
from decimal import Decimal

import psycopg
import pytest

from app.entry.lookup import DbEntryLookup, PoLineRef, WarehouseRef

RO_DSN = os.environ.get(
    "AGENT_TEST_RO_DSN",
    "postgresql://erp_agent_ro:change_me_ro@127.0.0.1:5432/erp")


def _try_pg() -> bool:
    try:
        psycopg.connect(RO_DSN, connect_timeout=2).close()
        return True
    except Exception:
        return False


requires_pg = pytest.mark.skipif(not _try_pg(), reason="local postgres not available")


class _Result:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def fetchone(self) -> dict | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[dict]:
        return list(self._rows)


class _FakeConn:
    """按顺序返回预置结果，并记录实际执行的 SQL 与参数。"""

    def __init__(self, results: list[list[dict]]) -> None:
        self._results = list(results)
        self.calls: list[tuple[str, object]] = []

    def execute(self, sql: str, args: object = None) -> _Result:
        self.calls.append((sql, args))
        return _Result(self._results.pop(0))

    def __enter__(self) -> "_FakeConn":
        return self

    def __exit__(self, *exc) -> bool:
        return False


def _line_row(**overrides) -> dict:
    row = {
        "po_line_id": 11,
        "material_id": 5,
        "material_code": "M-001",
        "material_name": "六角螺栓 M8",
        "po_qty": Decimal("100.0000"),
        "received_qty": Decimal("40.0000"),
        "unit_price": Decimal("1.2000"),
        "score": 0.87,
    }
    row.update(overrides)
    return row


def test_match_material_blank_keyword_skips_database(monkeypatch) -> None:
    def boom(*args, **kwargs):
        raise AssertionError("空关键词不应连接数据库")

    monkeypatch.setattr(psycopg, "connect", boom)

    assert DbEntryLookup("postgresql://unused/db").match_material(1, "   ") == []


def test_find_po_applies_approved_and_dept_filters(monkeypatch) -> None:
    conn = _FakeConn([
        [{"id": 7, "po_no": "PO-2026-0001", "supplier_name": "华东紧固件"}],
        [_line_row()],
    ])
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: conn)

    po = DbEntryLookup("postgresql://unused/db").find_po("PO-2026-0001", [2, 3])

    assert po is not None
    assert po.po_no == "PO-2026-0001"
    assert po.supplier_name == "华东紧固件"
    assert po.lines == (
        PoLineRef(
            po_line_id=11,
            material_id=5,
            material_code="M-001",
            material_name="六角螺栓 M8",
            po_qty=Decimal("100.0000"),
            received_qty=Decimal("40.0000"),
            unit_price=Decimal("1.2000"),
        ),
    )
    assert po.lines[0].remaining == Decimal("60.0000")

    head_sql, head_args = conn.calls[0]
    assert "po.status = 'APPROVED'" in head_sql
    assert "po.dept_id = ANY(%s)" in head_sql
    assert head_args == ["PO-2026-0001", [2, 3]]
    assert conn.calls[1][1] == (7,)


def test_find_po_without_dept_scope_omits_predicate(monkeypatch) -> None:
    conn = _FakeConn([
        [{"id": 7, "po_no": "PO-2026-0001", "supplier_name": ""}],
        [],
    ])
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: conn)

    po = DbEntryLookup("postgresql://unused/db").find_po("PO-2026-0001", None)

    assert po is not None and po.lines == ()
    assert "ANY(%s)" not in conn.calls[0][0]
    assert conn.calls[0][1] == ["PO-2026-0001"]


def test_find_po_missing_returns_none(monkeypatch) -> None:
    conn = _FakeConn([[]])
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: conn)

    assert DbEntryLookup("postgresql://unused/db").find_po("PO-404", None) is None
    assert len(conn.calls) == 1


def test_warehouses_maps_rows(monkeypatch) -> None:
    conn = _FakeConn([[{"id": 1, "code": "WH-A", "name": "主仓"}]])
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: conn)

    assert DbEntryLookup("postgresql://unused/db").warehouses() == [
        WarehouseRef(id=1, code="WH-A", name="主仓"),
    ]
    assert "FROM erp.md_warehouse" in conn.calls[0][0]


def test_match_material_prefers_ilike_hit_and_clamps_limit(monkeypatch) -> None:
    conn = _FakeConn([[_line_row()]])
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: conn)

    matches = DbEntryLookup("postgresql://unused/db").match_material(7, "六角螺栓", limit=50)

    assert len(matches) == 1
    assert matches[0].po_line.po_line_id == 11
    assert matches[0].score == 0.87
    sql, args = conn.calls[0]
    assert "public.similarity(m.name, %s)" in sql
    assert "public.word_similarity(%s, m.name)" in sql
    assert "pl.po_id = %s" in sql
    assert "m.name ILIKE %s OR m.code = %s" in sql
    assert args == ("六角螺栓", "六角螺栓", 7, "%六角螺栓%", "六角螺栓", 10)


def test_match_material_falls_back_to_similarity_ranking(monkeypatch) -> None:
    conn = _FakeConn([[], [_line_row(score=None)]])
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: conn)

    matches = DbEntryLookup("postgresql://unused/db").match_material(7, "螺栓", limit=3)

    assert len(conn.calls) == 2
    assert "ILIKE" not in conn.calls[1][0]
    assert conn.calls[1][1] == ("螺栓", "螺栓", 7, 3)
    assert matches[0].score == 0.0
    assert matches[0].po_line.remaining == Decimal("60.0000")


@requires_pg
@pytest.mark.integration
def test_find_po_only_returns_approved_and_filters_dept() -> None:
    lookup = DbEntryLookup(RO_DSN)
    with psycopg.connect(RO_DSN) as conn:
        try:
            conn.execute("SELECT po_no FROM erp.po_order LIMIT 1").fetchone()
        except psycopg.errors.InsufficientPrivilege:
            pytest.skip("erp_agent_ro 未获 erp.po_order 授权，本地库未执行 M3/M4 迁移")
        approved = conn.execute(
            "SELECT po_no, dept_id FROM erp.po_order "
            "WHERE status = 'APPROVED' ORDER BY id LIMIT 1"
        ).fetchone()
        other = conn.execute(
            "SELECT po_no FROM erp.po_order "
            "WHERE status <> 'APPROVED' ORDER BY id LIMIT 1"
        ).fetchone()

    if approved is None:
        pytest.skip("local db has no approved po_order")

    try:
        found = lookup.find_po(approved[0], None)
    except psycopg.errors.InsufficientPrivilege:
        pytest.skip("erp_agent_ro 缺少 erp.md_supplier SELECT，本地库未执行 18_doc_entry 授权")

    assert found is not None and found.po_no == approved[0]
    if approved[1] is not None:
        assert lookup.find_po(approved[0], [approved[1]]) is not None
        assert lookup.find_po(approved[0], [-1]) is None
    if other is not None:
        assert lookup.find_po(other[0], None) is None
