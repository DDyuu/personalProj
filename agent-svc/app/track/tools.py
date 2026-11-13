"""追踪场景的工具集。全 READ；签名对齐 AttributionTools（首参 run_id）。

内部直接用 psycopg 读只读账号，复用 sem.guard 的白名单校验。
审计可选——未注入 audit_client 时静默跳过，保证单元测试零依赖。
"""

from __future__ import annotations

import logging
import time
from typing import Any

import psycopg
from psycopg.rows import dict_row

from app.semantic.guard import GuardError, validate_sql
from app.semantic.scope import ScopeError, apply_scope

logger = logging.getLogger(__name__)

MAX_QUERY_ROWS = 500
ORDER_COLUMNS = ["po_no", "supplier_name", "order_date", "expected_date", "status"]
BATCH_COLUMNS = ["material_code", "material_name", "qty_on_hand", "age_days"]
RECEIPT_COLUMNS = ["grn_no", "po_no", "receipt_date", "warehouse_name", "status"]
MOVEMENT_COLUMNS = ["movement_date", "doc_no", "qty", "warehouse_name", "direction"]


class TrackTools:
    """追踪场景的只读工具集。

    Args:
        ro_dsn: 只读账号 DSN。
        audit_client: 可选的审计客户端，注入后每次调用上报 run_id/tool 名/耗时。
        user_id: 可选，审计用。
        dept_ids: 行级权限部门范围。None 表示全量（或未传身份），
            [] 表示用户没有任何部门且会被 apply_scope 拒绝。
        scope_columns: 可选的视图->权限列映射；不传时首次按需从元数据目录加载。
    """

    def __init__(self, ro_dsn: str, audit_client: Any = None,
                 user_id: int | None = None,
                 dept_ids: list[int] | None = None,
                 scope_columns: dict[str, str | None] | None = None) -> None:
        self._ro_dsn = ro_dsn
        self._audit = audit_client
        self._user_id = user_id
        self._dept_ids = dept_ids
        self._scope_columns = scope_columns
        self._seq = 0  # 内部审计序列号

    # ---------- 公共 API ----------

    def query_semantic(self, run_id: str, view: str,
                       filters: list[dict] | None = None,
                       columns: list[str] | None = None,
                       limit: int = 100) -> dict:
        """受限的 sem 视图查询——只允许 sem.v_* 前缀，强制 LIMIT，通过 guard 校验。

        filters 格式与 MCP query_semantic 一致：[{"column": col, "op": "=", "value": v}]。
        为与 AttributionTools 兼容，也接收 where: str 作为 filters 的简写。
        """
        view = (view or "").strip()
        if view.startswith("sem."):
            view = view[4:]
        if not view.startswith("v_"):
            return {"error": "only sem.v_* views allowed"}
        limit = min(max(int(limit), 1), MAX_QUERY_ROWS)

        sql = self._build_sem_sql(f"sem.{view}", filters, columns, limit)
        if sql is None:
            return {"error": "invalid filters"}

        return self._exec(run_id, "query_semantic",
                          {"view": view, "filters": filters, "columns": columns, "limit": limit},
                          sql)

    def get_purchase_order(self, run_id: str, po_no: str) -> dict:
        po_no = (po_no or "").strip()
        if not po_no:
            return {"error": "po_no is required", "found": False}
        sql = (
            "SELECT " + ", ".join(ORDER_COLUMNS) +
            " FROM sem.v_purchase_order"
            f" WHERE po_no = '{po_no.replace(chr(39), chr(39) * 2)}'"
            " LIMIT 10"
        )
        result = self._exec(run_id, "get_purchase_order",
                            {"po_no": po_no}, sql)
        result["found"] = bool(result.get("rows"))
        return result

    def get_grn(self, run_id: str, grn_no: str) -> dict:
        """按收货单号查收货记录——复用 sem.v_receipt 视图，对齐 AttributionTools.get_grn。"""
        grn_no = (grn_no or "").strip()
        if not grn_no:
            return {"error": "grn_no is required", "found": False}
        sql = (
            "SELECT " + ", ".join(RECEIPT_COLUMNS) +
            " FROM sem.v_receipt"
            f" WHERE grn_no = '{grn_no.replace(chr(39), chr(39) * 2)}'"
            " LIMIT 20"
        )
        result = self._exec(run_id, "get_grn",
                            {"grn_no": grn_no}, sql)
        result["found"] = bool(result.get("rows"))
        return result

    def get_inventory_batches(self, run_id: str, material_code: str) -> dict:
        material_code = (material_code or "").strip()
        if not material_code:
            return {"error": "material_code is required", "found": False}
        sql = (
            "SELECT " + ", ".join(BATCH_COLUMNS) +
            " FROM sem.v_inventory_batch"
            f" WHERE material_code = '{material_code.replace(chr(39), chr(39) * 2)}'"
            " ORDER BY age_days"
            " LIMIT 200"
        )
        result = self._exec(run_id, "get_inventory_batches",
                            {"material_code": material_code}, sql)
        result["found"] = bool(result.get("rows"))
        return result

    def get_stock_movement(self, run_id: str, material_code: str,
                           days: int = 30) -> dict:
        """查物料最近 N 天的出入库流水。

        走 sem.v_stock_movement，与其它工具共用 guard 和行级权限，
        不再直接读 erp.st_movement 基础表。
        """
        material_code = (material_code or "").strip()
        if not material_code:
            return {"error": "material_code is required"}
        days = max(1, min(int(days), 365))
        escaped = material_code.replace("'", "''")
        sql = (
            "SELECT occurred_at::date AS movement_date, "
            "coalesce(ref_type || '-' || ref_id::text, ref_type, ref_id::text, '') "
            "AS doc_no, "
            "qty, warehouse_code AS warehouse_name, move_type AS direction "
            "FROM sem.v_stock_movement "
            f"WHERE material_code = '{escaped}' "
            f"AND occurred_at >= CURRENT_DATE - INTERVAL '{days} days' "
            "ORDER BY occurred_at DESC LIMIT 200"
        )
        return self._exec(run_id, "get_stock_movement",
                          {"material_code": material_code, "days": days}, sql)

    def stock_coverage(self, run_id: str, days: int = 90,
                       top_n: int = 8) -> dict:
        """按物料估算库存可支撑天数。

        系统没有安全库存字段，这里用“在库数量 ÷ 近 N 天日均出库量”
        作为补货参考口径，并带出在途未收数量，避免只看库存做判断。
        """
        days = max(7, min(int(days), 365))
        top_n = max(1, min(int(top_n), 20))
        sql = (
            "SELECT s.material_code, s.material_name, s.qty_on_hand, "
            "s.stock_amount, coalesce(o.out_qty, 0) AS out_qty, "
            f"round(coalesce(o.out_qty, 0) / {days}.0, 4) AS avg_daily_out, "
            "CASE WHEN coalesce(o.out_qty, 0) > 0 "
            f"THEN round(s.qty_on_hand / (o.out_qty / {days}.0), 1) "
            "ELSE NULL END AS days_of_supply, "
            "coalesce(p.open_qty, 0) AS open_qty "
            "FROM (SELECT material_code, max(material_name) AS material_name, "
            "sum(qty_on_hand) AS qty_on_hand, sum(amount) AS stock_amount "
            "FROM sem.v_inventory_batch GROUP BY material_code) s "
            "LEFT JOIN (SELECT material_code, sum(qty) AS out_qty "
            "FROM sem.v_stock_movement WHERE move_type = 'OUT' "
            f"AND occurred_at >= CURRENT_DATE - INTERVAL '{days} days' "
            "GROUP BY material_code) o ON o.material_code = s.material_code "
            "LEFT JOIN (SELECT material_code, sum(open_qty) AS open_qty "
            "FROM sem.v_purchase_order_line WHERE open_qty > 0 "
            "GROUP BY material_code) p ON p.material_code = s.material_code "
            "ORDER BY days_of_supply ASC NULLS LAST, s.qty_on_hand ASC "
            f"LIMIT {top_n}"
        )
        return self._exec(run_id, "stock_coverage",
                          {"days": days, "top_n": top_n}, sql)

    def match_material(self, run_id: str, keyword: str,
                       po_no: str | None = None) -> dict:
        """用 pg_trgm similarity 模糊匹配物料。

        入口在 erp.md_material；若给了 po_no 则只查该 PO 行上下文中的物料，
        否则全库搜。
        """
        keyword = (keyword or "").strip()
        if not keyword:
            return {"error": "keyword is required", "rows": []}

        if po_no:
            sql = (
                "SELECT m.code AS material_code, m.name AS material_name, "
                "       GREATEST(public.similarity(m.name, %s), "
                "public.word_similarity(%s, m.name)) AS score "
                "FROM erp.po_line pl JOIN erp.md_material m ON m.id = pl.material_id "
                "JOIN erp.po_order po ON po.id = pl.po_id "
                "WHERE po.po_no = %s "
                "  AND (m.name ILIKE %s OR m.code = %s) "
                "ORDER BY score DESC LIMIT 5"
            )
            params = [keyword, keyword, po_no, f"%{keyword}%", keyword]
        else:
            sql = (
                "SELECT code AS material_code, name AS material_name, "
                "       GREATEST(public.similarity(name, %s), "
                "public.word_similarity(%s, name)) AS score "
                "FROM erp.md_material "
                "WHERE name ILIKE %s OR code ILIKE %s "
                "ORDER BY score DESC LIMIT 10"
            )
            params = [keyword, keyword, f"%{keyword}%", f"%{keyword}%"]

        return self._exec_raw(run_id, "match_material",
                              {"keyword": keyword, "po_no": po_no},
                              sql, tuple(params))

    # ---------- 内部 helper ----------

    def _build_sem_sql(self, view: str, filters: list[dict] | None,
                       columns: list[str] | None, limit: int) -> str | None:
        col_part = ", ".join(columns) if columns else "*"
        sql = f"SELECT {col_part} FROM {view}"
        if filters:
            clauses = []
            args_values: list[str] = []
            for f in filters:
                col = f.get("column", "")
                op = f.get("op", "=")
                val = f.get("value")
                if not col or op not in ("=", "!=", ">", ">=", "<", "<=", "ILIKE", "LIKE"):
                    continue
                if isinstance(val, str):
                    escaped = val.replace("'", "''")
                    clauses.append(f"{col} {op} '{escaped}'")
                elif val is None:
                    clauses.append(f"{col} IS NULL")
                else:
                    clauses.append(f"{col} {op} {val}")
            if clauses:
                sql += " WHERE " + " AND ".join(clauses)
        sql += f" LIMIT {limit}"
        return sql

    def _exec(self, run_id: str, tool_name: str, args: dict, sql: str) -> dict:
        started = time.monotonic()
        try:
            try:
                sql = validate_sql(sql).sql
            except GuardError as exc:
                self._audit_touch(run_id, tool_name, args, started, False)
                return {"error": f"invalid sql: {exc}"}

            try:
                sql = self._apply_row_scope(sql)
            except ScopeError as exc:
                self._audit_touch(run_id, tool_name, args, started, False)
                return {"error": f"data scope denied: {exc}"}

            with psycopg.connect(
                self._ro_dsn,
                options="-c default_transaction_read_only=on",
                row_factory=dict_row,
            ) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    rows = cur.fetchall()
                    row_count = len(rows)
            self._audit_touch(run_id, tool_name, args, started, True)
            return {"columns": list(rows[0].keys()) if rows else [],
                    "rows": rows,
                    "row_count": row_count,
                    "sql": sql}
        except psycopg.Error as exc:
            self._audit_touch(run_id, tool_name, args, started, False)
            return {"error": str(exc)}
        except Exception as exc:
            self._audit_touch(run_id, tool_name, args, started, False)
            return {"error": f"{type(exc).__name__}: {exc}"}

    def _apply_row_scope(self, sql: str) -> str:
        """按 dept_ids 注入行级权限；None 表示全量，不改写 SQL。"""
        if self._dept_ids is None:
            return sql
        if self._scope_columns is None:
            # 延迟加载，避免构造工具时就要求元数据库可用
            from app.semantic.read import scope_columns
            self._scope_columns = scope_columns()
        return apply_scope(sql, self._scope_columns, self._dept_ids)

    def _exec_raw(self, run_id: str, tool_name: str, args: dict,
                  sql: str, params: tuple) -> dict:
        """不走 guard 的直接 SQL——仅用于物料主数据检索（不含部门归属）。"""
        started = time.monotonic()
        try:
            with psycopg.connect(
                self._ro_dsn,
                options="-c default_transaction_read_only=on",
                row_factory=dict_row,
            ) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                    rows = cur.fetchall()
            self._audit_touch(run_id, tool_name, args, started, True)
            return {"rows": rows, "row_count": len(rows)}
        except psycopg.Error as exc:
            self._audit_touch(run_id, tool_name, args, started, False)
            return {"error": str(exc)}
        except Exception as exc:
            self._audit_touch(run_id, tool_name, args, started, False)
            return {"error": f"{type(exc).__name__}: {exc}"}

    def _audit_touch(self, run_id: str, tool_name: str, args: dict,
                     started: float, ok: bool) -> None:
        if self._audit is None or not run_id:
            return
        try:
            self._seq += 1
            self._audit.tool_call(
                run_id, self._user_id or 0, self._seq,
                tool_name, args,
                int((time.monotonic() - started) * 1000),
                ok, mode="interactive",
            )
        except Exception:
            logger.warning("TrackTools 审计 tool_call 失败", exc_info=True)
