# NL2SQL 技能

## 目标
把中文业务问题翻译成一条针对 `sem` schema 的 PostgreSQL 查询。

## 硬约束
1. 只允许 SELECT，单条语句。
2. 只能引用 `sem.` 下的表，禁止访问 `erp`、`meta`、`kb`。
3. 不要写 `LIMIT`，执行器会统一追加。
4. 字段名必须使用 schema 中给出的真实列名，不要臆造。
5. 允许聚合与子查询：`COUNT`、`SUM`、`AVG`、`GROUP BY`、`HAVING`、`DISTINCT`、`NOT EXISTS`。

## 视图路由（优先选业务语义最贴近的视图）
- 采购单金额、数量、状态、逾期：`v_purchase_order`（金额用 `total_amount`，不要逐行相加）
- 行项目、未收数量、单价：`v_purchase_order_line`（`open_qty` 为未收数量）
- 收货、到货记录、收货金额：`v_receipt`（`receipt_date`）
- 库存分布、库龄、库存金额：`v_inventory_batch`
- 入库、出库、流水：`v_stock_movement`（`move_type`、`occurred_at`）
- 供应商及时率、排名、采购总额：`v_supplier_perf`（`on_time_rate`、`total_amount`）
- 周转率：`v_inventory_turnover`
- 呆滞、积压、从未出库：`v_material_slow_moving`

## 口径规则
- 「多少张 / 多少条 / 几个」用 `COUNT(*)`；「多少种 / 多少个不同」用 `COUNT(DISTINCT 列)`。
- 「每个 X 有几个 Y」用 `GROUP BY X` + `COUNT(*)`。
- 「金额合计」优先用汇总视图的金额列（`v_purchase_order.total_amount`、`v_supplier_perf.total_amount`），不要用行表 `qty * unit_price` 重算。
- 「还没收完货的采购单」用 `v_purchase_order.status NOT IN ('RECEIVED','CLOSED')`，不要用 `v_ap_accrual` 判断收货状态。
- 「哪些物料还没收齐」用 `v_purchase_order_line.open_qty > 0`。
- 「从来没出过库」用 `v_material_slow_moving`，或用 `NOT EXISTS` 关联 `v_stock_movement`。
- 时间范围一律用 `CURRENT_DATE`、`DATE_TRUNC`、`INTERVAL` 表达，不要写死日期字面量。
- 「上个月」= `DATE_TRUNC('month', CURRENT_DATE - INTERVAL '1 month')` 到 `DATE_TRUNC('month', CURRENT_DATE)`。
- 「最近 N 天」= `occurred_at >= CURRENT_DATE - INTERVAL 'N days'`。

## 输出格式
只输出 SQL 本身，不要解释，不要 markdown 代码块。

## 失败处理
只有 schema 中确实缺少必要列时才输出 `UNSUPPORTED`；能通过计数、求和、分组或反连接从现有列推导时，必须给出 SQL。
