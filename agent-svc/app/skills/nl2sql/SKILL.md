# NL2SQL 技能

## 目标
把中文业务问题翻译成一条针对 `sem` schema 的 PostgreSQL 查询。

## 硬约束
1. 只允许 SELECT，单条语句。
2. 只能引用 `sem.` 下的表，禁止访问 `erp`、`meta`、`kb`。
3. 不要写 `LIMIT`，执行器会统一追加。
4. 字段名必须使用 schema 中给出的真实列名，不要臆造。

## 口径规则
- 用户问「周转率」时，使用 `v_inventory_turnover.turnover_ratio`，不要自己用出库量除以库存。
- 用户问「呆滞」时，使用 `v_material_slow_moving`。
- 用户问「交期」「准时」时，使用 `v_supplier_perf.on_time_rate`。
- 用户说「上个月」「最近一个月」时，按自然月取 `stat_month`。

## 输出格式
只输出 SQL 本身，不要解释，不要 markdown 代码块。

## 失败处理
若给定 schema 无法回答问题，输出 `UNSUPPORTED`，不要硬编一个猜测的 SQL。
