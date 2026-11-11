# 应付最小闭环（M6）Spec

## Why

M0-M5 已把「采购订单 → 收货过账 → 批次库存」与四个 AI 场景跑通，但链路止于库存，没有回答「这批货到底该付多少钱、账上暂估了多少」。M6 以最小代价补上应付域：发票登记 → 三单匹配（PO 行 / 已过账收货 / 累计已开票）→ 差异分级与人工放行 → 暂估生成与结算，形成采购到应付的完整业务链，并给归因增加财务视角。

M6 是追加型里程碑（设计文档第 13 节）：不修改已有 Java 业务模块，只新增 `erp-ap` 模块、3 个语义视图、1 组只读工具与 1 个事件。

## What Changes

- 新增 Maven 模块 `erp-ap`：发票登记、三单匹配、差异放行、暂估生成与结算。
- 新增 4 张表：`erp.ap_invoice`、`erp.ap_invoice_line`、`erp.ap_match`、`erp.ap_accrual`。
- 新增 3 个语义视图：`sem.v_ap_invoice`、`sem.v_ap_invoice_match`、`sem.v_ap_accrual`，并写入 `meta` 字典。
- 新增 REST：发票登记/查询/放行、暂估生成/查询。
- 新增领域事件 `erp.invoice.received`（设计文档 15.1 预留契约）。
- 新增 MCP 只读工具 `get_ap_invoice`、`list_ap_accruals` 与资源 `erp://ap/invoice/{invoice_no}`。
- 归因新增财务视角（可选）：发票价差、暂估差异进入规则筛与归因子图。
- 桌面端新增第 4 个页签「应付匹配」：发票列表、登记、匹配明细、差异放行、暂估面板。
- 新增端到端演示脚本 `deploy/demo_m6.py`。
- 顺手修复 M5 遗留：`erp_agent_ro` 补 `erp.st_movement` 的 `SELECT` 授权。

## Impact

- Affected specs：设计文档 4.2、7.3、9.1、13（M6）、15.1、15.2（L1 应付）
- Affected code：
  - `deploy/initdb/19_ap.sql`（新增）、`deploy/demo_m6.py`（新增）
  - `erp/pom.xml`、`erp/erp-admin/pom.xml`（仅模块/依赖注册）
  - `erp/erp-ap/**`（新增模块）
  - `agent-svc/app/mcp/{tools,resources}.py`、`app/attribution/{rules,service}.py`、`app/events/consumer.py`（仅新增分支/注册）
  - `desktop/src/{api.js,App.vue}`、`desktop/src/views/ApView.vue`（新增视图 + 页签注册）

## ADDED Requirements

### Requirement: 发票登记

系统 SHALL 在 Java 侧以事务方式登记供应商发票，登记同时完成三单匹配；Python 与前端不得直接写应付表。

#### Scenario: 正常登记
- **WHEN** 提交发票号、供应商、PO、发票日期与至少一行物料/数量/单价
- **THEN** 创建 `ap_invoice`、`ap_invoice_line`、`ap_match`，返回发票详情与匹配结果

#### Scenario: 重复发票
- **WHEN** 同一供应商下发票号已存在
- **THEN** 返回 409，不创建任何行

#### Scenario: 供应商与 PO 不一致
- **WHEN** 发票供应商与 PO 的供应商不同
- **THEN** 返回 422，不创建发票

### Requirement: 三单匹配

系统 SHALL 以「PO 行数量/单价 + 已过账收货数量 + 累计已开票数量」为口径逐行匹配，阈值硬编码，不交给模型判断。

#### Scenario: 完全匹配
- **WHEN** 本次开票数量不超过“已收数量 − 累计已开票数量”，且单价偏差不超过 5%
- **THEN** 该行 `status=MATCHED`，发票 `status=MATCHED`

#### Scenario: 价格差异
- **WHEN** 单价偏差大于 5%
- **THEN** 该行 `status=PRICE_VARIANCE`，记录 `price_diff_pct` 与 `amount_diff`，发票 `status=VARIANCE`，允许人工放行

#### Scenario: 数量超开
- **WHEN** 本次开票数量大于剩余可开票数量，或该 PO 行尚未过账收货
- **THEN** 该行 `status=QTY_OVER` 或 `NO_RECEIPT`，发票 `status=EXCEPTION`，需人工附理由放行

#### Scenario: 物料不在 PO 中
- **WHEN** 发票行的物料无法在该 PO 行项目内唯一确定
- **THEN** 该行 `status=NO_PO_LINE`，发票 `status=EXCEPTION`

### Requirement: 差异放行

系统 SHALL 只允许 `VARIANCE` / `EXCEPTION` 状态的发票被人工放行，并记录放行人、时间与理由。

#### Scenario: 放行价格差异
- **WHEN** 用户对 `VARIANCE` 发票提交放行
- **THEN** 发票转 `APPROVED`，写入 `approved_by/approved_at/match_note`

#### Scenario: 放行阻断差异
- **WHEN** 用户对 `EXCEPTION` 发票提交放行但理由为空
- **THEN** 返回 422，状态不变

#### Scenario: 重复放行
- **WHEN** 对已 `APPROVED` 或 `MATCHED` 的发票再次放行
- **THEN** 返回 409

### Requirement: 暂估生成与结算

系统 SHALL 按期间生成“已收货未开票”的暂估明细，并在后续发票匹配时自动结算同一 PO 行的暂估。

#### Scenario: 生成暂估
- **WHEN** 用户为 `YYYY-MM` 期间生成暂估
- **THEN** 按截止月末的已过账收货数量减已开票数量，乘以 PO 单价写入 `ap_accrual`，状态 `OPEN`

#### Scenario: 幂等重算
- **WHEN** 同一期间重复生成
- **THEN** 只更新 `OPEN` 行，`SETTLED` 行不覆盖，不产生重复记录

#### Scenario: 发票结算暂估
- **WHEN** 发票行匹配到某 PO 行且该行无阻断
- **THEN** 该 PO 行在发票所属期间及之前的 `OPEN` 暂估转 `SETTLED`，回写 `invoice_id`

### Requirement: 事件与语义层

系统 SHALL 在发票登记事务提交后发布 `erp.invoice.received`，并提供 3 个只读语义视图供 Agent 查询。

#### Scenario: 发布事件
- **WHEN** 发票登记成功
- **THEN** 事件信封包含 `invoiceId/invoiceNo/supplierId/poNo/matchStatus/amountTotal/occurredAt`，事务回滚时不发布

#### Scenario: 语义视图
- **WHEN** 以只读账号查询 `sem.v_ap_invoice` / `sem.v_ap_invoice_match` / `sem.v_ap_accrual`
- **THEN** 查询成功，且视图包含 `dept_id` 供行级权限注入

### Requirement: Agent 只读能力

系统 SHALL 在 MCP 中提供应付只读工具，风险级别为 READ，并复用现有权限注入与审计。

#### Scenario: 查询发票
- **WHEN** 调用 `get_ap_invoice(invoice_no)`
- **THEN** 返回发票头、行项目、匹配结果，且只返回当前用户数据权限内的数据

#### Scenario: 查询暂估
- **WHEN** 调用 `list_ap_accruals(period)`
- **THEN** 返回该期间暂估列表与合计金额

### Requirement: 归因财务视角（可选）

系统 SHALL 在发票事件命中差异阈值时，将价差/暂估差异送入既有归因子图，输出带财务证据的结论。

#### Scenario: 价格差异归因
- **WHEN** 收到 `matchStatus=VARIANCE` 且 `abs(amountDiff) >= 500`
- **THEN** 生成 finding，证据引用 `sem.v_ap_invoice_match` 与 PO 单价，建议动作面向采购/财务角色

## MODIFIED Requirements

### Requirement: MCP 视图白名单

`agent-svc/app/mcp/query.py` 的视图白名单 SHALL 增加 3 个 `v_ap_*` 视图；不改变既有视图的权限注入逻辑。

### Requirement: 事件消费注册

`agent-svc/app/events/consumer.py` SHALL 新增 `erp.invoice.received` 订阅分支；既有事件处理函数不变。

## REMOVED Requirements

无。
