"""归因子图的工具集。全部 READ 级；kb 工具经 MCP Client 调用。

sem 查询复用 guard 的白名单校验（硬编码只放行 sem. 前缀），
但巡检以系统身份运行，行级权限按全量处理——不做用户谓词注入。
"""

from __future__ import annotations

import psycopg

from app.semantic.guard import GuardError, validate_sql

MAX_QUERY_ROWS = 200


class AttributionTools:
    def __init__(self, ro_dsn: str, kb_client) -> None:
        self._ro_dsn = ro_dsn
        self._kb = kb_client

    def query_semantic(self, run_id: str, view: str, where: str = "",
                       limit: int = 20) -> dict:
        """受限的 sem 视图查询：只允许 sem. 前缀、SELECT、强制 LIMIT。"""
        view = view.strip()
        if not view.startswith("sem.v_"):
            return {"error": "only sem.v_* views allowed"}
        limit = min(max(int(limit), 1), MAX_QUERY_ROWS)
        sql = f"SELECT * FROM {view}"
        if where:
            sql += f" WHERE {where}"
        sql += f" LIMIT {limit}"
        try:
            sql = validate_sql(sql).sql
        except GuardError as exc:
            return {"error": f"invalid sql: {exc}"}
        try:
            with psycopg.connect(self._ro_dsn, options="-c default_transaction_read_only=on") as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    cols = [d[0] for d in cur.description]
                    rows = [dict(zip(cols, [str(v) for v in row])) for row in cur.fetchall()]
                    return {"columns": cols, "rows": rows, "row_count": len(rows)}
        except psycopg.Error as exc:
            return {"error": str(exc)}

    def get_po(self, run_id: str, po_no: str) -> dict:
        return self.query_semantic(run_id, "sem.v_purchase_order",
                                   where=f"po_no = '{po_no}'")

    def get_grn(self, run_id: str, grn_no: str) -> dict:
        return self.query_semantic(run_id, "sem.v_receipt",
                                   where=f"grn_no = '{grn_no}'")

    def search_policy(self, run_id: str, query: str, top_k: int = 4) -> dict:
        return self._kb.call(run_id, "search_policy", {"query": query, "top_k": top_k})

    def search_cases(self, run_id: str, query: str, top_k: int = 3) -> dict:
        return self._kb.call(run_id, "search_cases", {"query": query, "top_k": top_k})


TOOL_SPECS = [
    {"name": "query_semantic",
     "desc": "查询 sem 语义视图（如 v_purchase_order / v_inventory_batch / "
             "v_material_slow_moving / v_supplier_perf），where 用 SQL 条件",
     "args": {"view": "str", "where": "str 可选", "limit": "int 可选"}},
    {"name": "get_po", "desc": "按采购单号查采购订单", "args": {"po_no": "str"}},
    {"name": "get_grn", "desc": "按收货单号查收货记录", "args": {"grn_no": "str"}},
    {"name": "search_policy", "desc": "检索制度条款原文", "args": {"query": "str"}},
    {"name": "search_cases", "desc": "召回相似历史归因案例", "args": {"query": "str"}},
]


def tools_prompt() -> str:
    lines = ["可用工具（每步只能调用一个）："]
    for spec in TOOL_SPECS:
        lines.append(f"- {spec['name']}({', '.join(spec['args'])}): {spec['desc']}")
    return "\n".join(lines)
