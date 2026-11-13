# ERP 业务主体 + 右侧 Agent 停靠栏 重构设计

日期：2026-11-13
状态：待评审
关联：[总设计](2026-11-10-erp-agent-platform-design.md)、[架构详解](../../architecture.md)

## 1. 背景与目标

当前桌面端是「一个外壳 + 7 个 AI 页签」：智能问数、采购助手、单据录入、对话录入、业务追踪、应付匹配、供应商风险。传统 ERP 业务（采购订单、收货单、库存、主数据）没有界面，后端也只暴露了审批与过账两个写端点。结果是产品定位与界面结构不一致——README 讲的是「传统 ERP + AI 增强」，实际看到的却是一个纯 Agent 控制台。

本次重构把界面结构改成与产品定位一致：

- **中间是传统业务主体**：工作台、采购订单、收货管理、库存查询、应付发票。
- **右边才是 Agent**：常驻停靠栏承载问数 / 采购助手 / 业务追踪，重交互场景走全屏弹层。
- **两侧不是两个应用**：业务详情可以一键「问 Agent」，把单号带进追踪；业务写入与 Agent 写入仍然共用同一条「草稿 → 人工确认」边界。

目标是让项目在演示时能完整讲出两条链路：

1. 传统人工链路：新建采购单 → 审批 → 生成收货单 → 过账入库 → 库存可见 → 登记发票 → 三单匹配。
2. Agent 链路：自然语言取数 / 单据抽取 / 异常归因 / 多步追踪，产物只落在「待确认动作」，由人在业务界面确认。

## 2. 非目标

- 不改 `agent-svc`（Python）任何代码，不改 MCP 工具、语义层、归因与抽取逻辑。
- 不改数据库结构，不新增迁移脚本：现有 `deploy/initdb` 表已覆盖全部查询与写入字段。
- 不重写 `EntryView`、`EntryChatView`、`SupplierRiskView` 的内部逻辑与样式，只把它们挂到全屏弹层。
- 不新增采购申请、询价、退货、调拨等 ERP 扩展模块。
- 不做通用表格组件、状态管理框架或路由库，保持现有「单壳 + 局部状态」风格。
- 不新增 Agent 事件类型；新建采购单不发布领域事件，审批与过账沿用既有事件。

## 3. 总体布局

```
┌─────────┬──────────────────────────────────────────────┬────────────────────┐
│ 业务导航 │ 顶栏：页面标题 / 权限徽标 / Agent 面板开关      │  Agent 停靠栏       │
│         ├──────────────────────────────────────────────┤  问数 · 助手 · 追踪 │
│ 工作台   │                                              │ ┌────────────────┐ │
│ 采购订单 │           传统业务主体（自适应填满）            │ │ 对话 / 结果     │ │
│ 收货管理 │                                              │ │                │ │
│ 库存查询 │                                              │ └────────────────┘ │
│ 应付发票 │                                              │  输入区             │
└─────────┴──────────────────────────────────────────────┴────────────────────┘
                                     ↓「更多」
                    全屏弹层：单据录入 / 对话录入 / 供应商风险
```

三栏宽度：左栏沿用现有 236px（窄屏折成 88px 图标栏）；中间 `flex: 1` 自适应；右栏三态可切换：

| 状态 | 宽度 | 说明 |
|---|---|---|
| collapsed | 56px | 只留三个场景图标与展开按钮，中间业务区占满 |
| normal | 400px | 默认状态 |
| wide | 工作区宽度的 60%，上限 760px | 处理表格型 Agent 结果时展宽 |

折叠状态与当前页签只存在内存中，不持久化。

## 4. 前端设计

### 4.1 应用外壳（`desktop/src/App.vue` 重写）

- 左栏导航收敛为 5 个业务入口：`工作台 / 采购订单 / 收货管理 / 库存查询 / 应付发票`，移除原来的 7 个 AI 页签。
- 顶栏保留页面标题、日期、数据权限徽标与「只读智能层」徽标，新增右侧 Agent 面板开关（折叠 / 常驻 / 展宽）。
- 主区域结构改为横向分栏：`<main class="biz-main">` + `<AgentDock>`。
- 全屏弹层用单个 `el-dialog`（`width="92%"`、`top="4vh"`、`destroy-on-close`）按 `overlayKey` 动态挂载 `EntryView` / `EntryChatView` / `SupplierRiskView`。
- 登录态、登出、`initBackend()` 逻辑保持不变。

### 4.2 业务视图

五个视图统一采用 `<div class="biz-page">`（内边距 24px，纵向滚动），不再使用 `max-width: 1520px` 的居中 `.page`，因为中间区域宽度本身受右栏挤压。

**工作台 `WorkbenchView`**

- 6 个 KPI 卡：待审批采购单、未收齐订单、库存总额、草稿收货单、待放行发票、异常发票。
- 两条待办列表：逾期未收齐订单 Top5（点击进采购单详情）、异常/价差发票 Top5（点击跳到应付页签并选中）。
- 3 个快捷入口：新建采购单、单据录入、供应商风险。

**采购订单 `PurchaseOrderView`**

- 筛选：状态下拉（ALL / DRAFT / APPROVED / CLOSED）、关键字（单号或供应商）、供应商下拉。
- 表格列：采购单号、供应商、下单日期、交期、状态、行数、总数量、已收数量、收货进度、金额、来源（人工 / Agent）。
- 详情用 `el-drawer`（右侧 560px）：头信息 + 行明细 + 关联收货单；操作区按状态显示「审批」「生成收货单」「问 Agent」。
- 新建用 `CreatePurchaseOrderDialog`：供应商、下单日期、交期、动态行（物料下拉 + 数量 + 单价 + 删除），底部实时显示合计。

**收货管理 `ReceiptView`**

- 筛选：状态下拉（ALL / DRAFT / POSTED）、关键字（收货单号 / 采购单号 / 供应商）。
- 表格列：收货单号、采购单号、供应商、收货日期、仓库、状态、收货数量、收货金额、来源。
- 详情抽屉：头信息 + 行明细（物料、数量、批次号、单价、金额）；DRAFT 状态显示「过账」。
- 「从采购单生成收货单」入口在采购单详情里，不在本页另设空白新建。

**库存查询 `InventoryView`**

- 顶部 4 个指标：批次数、库存总额、呆滞批次数（库龄 ≥ 180 天）、物料种类。
- 分段切换「批次库存 / 库存流水」两个表格。
- 批次表：物料编码、名称、规格、仓库、批次号、在库数量、单位成本、金额、入库日期、库龄。
- 流水表：发生时间、物料、仓库、类型（IN/OUT/ADJ）、数量、金额、来源单据。
- 筛选：物料关键字、仓库下拉。

**应付发票 `ApView`**

- 现有内容整体搬入中间区：三单匹配列表、发票详情、差异行高亮、放行、暂估列表与生成。
- 仅调整根布局（去掉 `.page` 居中约束、允许宽度自适应），并新增一个 `invoiceFocusTick` 监听以支持工作台跳转；业务逻辑与接口调用不动。

### 4.3 Agent 停靠栏（新增 `components/AgentDock.vue`）

- 结构：头部（场景页签 + 折叠/展宽按钮 + 「更多」下拉）、内容区、当前上下文条。
- 三个页签复用现有视图：`ChatView`（问数）、`AssistantView`（采购助手）、`TrackView`（业务追踪）。
- 这三个视图新增 `compact` 布尔 prop，根节点加 `compact` 类，只做密度适配：
  - 收紧外边距与面板内边距；
  - 表单控件改为纵向堆叠、占满宽度；
  - 隐藏装饰性说明区块（如 `ChatView` 的三步 idle 条、`TrackView` 的 idle 流程图）；
  - 表格外层允许横向滚动。
  - **不改任何请求、状态与事件逻辑。**
- 切换页签时保留各视图组件实例（`v-show`），避免对话内容丢失。
- 「更多」下拉三项：单据录入、对话录入、供应商风险，点击后通过 `App.vue` 打开对应全屏弹层。
- 右栏视觉：背景 `var(--surface)`，左侧 1px `var(--line-strong)` 分隔，顶部 3px 强调色条；与中间业务区的纸面色形成层级差，但不使用深色，以免与现有浅色对话视图冲突。

### 4.4 跨组件联动

新增 `desktop/src/workbenchState.js`（同时承载业务导航焦点与 Agent 停靠栏状态），导出一个模块级 `reactive` 对象：

```js
export const agentDock = reactive({
  mode: 'normal',      // collapsed | normal | wide
  tab: 'chat',         // chat | assistant | track
  pendingTarget: ''    // 待预填的追踪目标
});

export function askAgent(targetRef) {
  agentDock.mode = agentDock.mode === 'collapsed' ? 'normal' : agentDock.mode;
  agentDock.tab = 'track';
  agentDock.pendingTarget = targetRef;
}
```

- 业务详情里的「问 Agent」按钮调用 `askAgent(poNo)` 或 `askAgent(grnNo)`。
- `TrackView` 新增 `prefill` prop 并 `watch`：值变化时写入 `targetRef` 输入框，**不自动提交**，避免用户没看清就发起一次 Agent 调用。
- 这是本次唯一的跨组件状态，不引入 Pinia / Vuex。

### 4.5 前端接口封装（`desktop/src/api.js`）

新增函数，命名与现有风格一致：

```
getWorkbench(token)
listPurchaseOrders(token, { status, keyword, supplierCode, limit, offset })
getPurchaseOrder(token, id)
createPurchaseOrder(token, payload)
createReceiptFromPo(token, poId, payload)
listReceipts(token, { status, keyword, limit, offset })
getReceipt(token, id)
listStockBatches(token, { keyword, warehouseCode, limit })
listStockMovements(token, { keyword, moveType, limit })
getStockSummary(token)
listMasterSuppliers(token)
listMasterWarehouses(token)
listMasterMaterials(token, keyword)
```

## 5. 后端设计

### 5.1 分层

沿用现有约定：Controller 放 `erp-admin`（需要 `LoginUser` 与安全类型），查询/写入服务放领域模块（只接收 `List<Long> deptIds`、`Long userId` 等原始参数，不依赖 Spring Security）。

| 模块 | 新增 |
|---|---|
| `erp-base` | `MasterDataQueryService`（`pom.xml` 补 `spring-boot-starter-jdbc` 与 test 依赖） |
| `erp-trade` | `PoQueryService`（列表 / 详情 / 新建）、`GrnQueryService`（列表 / 详情 / 从采购单生成） |
| `erp-stock` | `StockQueryService`（批次 / 流水 / 汇总） |
| `erp-admin` | `BizPurchaseController`、`BizReceiptController`、`BizStockController`、`BizMasterDataController`、`BizWorkbenchController`、`BizWorkbenchService`、`BizScopeSupport` |

`BizWorkbenchService` 是跨模块只读视图，放在 `erp-admin` 组合根，直接用 `JdbcTemplate` 聚合，不反向依赖领域模块。

`BizScopeSupport` 提供三个方法，替代 5 份重复代码：

```java
LoginUser currentUser(Authentication authentication);
List<Long> scope(LoginUser user);   // all -> null；dept -> deptIds（可能为空）
Long deptId(LoginUser user);
```

### 5.2 查询 API 契约

统一前缀 `/api/biz`，全部要求 JWT。列表接口返回 `{ "items": [...], "total": n }`；`limit` 默认 50、上限 200，`offset` 默认 0。金额字段为 JSON number，日期为 `yyyy-MM-dd`，时间为 ISO-8601 字符串。

**`GET /api/biz/workbench`**

```json
{
  "kpi": {
    "pendingPoCount": 12,
    "openPoCount": 8,
    "draftGrnCount": 3,
    "stockAmount": 1234567.89,
    "pendingInvoiceCount": 4,
    "exceptionInvoiceCount": 2
  },
  "overdueOrders": [
    { "id": 1, "poNo": "PO-20240101-001", "supplierName": "供应商A",
      "expectedDate": "2024-01-20", "openQty": 120, "overdueDays": 15 }
  ],
  "riskyInvoices": [
    { "id": 3, "invoiceNo": "INV-001", "supplierName": "供应商A",
      "status": "EXCEPTION", "amountTotal": 50000 }
  ]
}
```

口径：

| 字段 | 口径 |
|---|---|
| `pendingPoCount` | `po_order.status = 'DRAFT'` |
| `openPoCount` | `po_order.status = 'APPROVED'` 且存在 `po_line.qty > received_qty` |
| `draftGrnCount` | `grn_receipt.status = 'DRAFT'` |
| `stockAmount` | `sum(st_batch.qty_on_hand * unit_cost)` |
| `pendingInvoiceCount` | `ap_invoice.status IN ('VARIANCE','EXCEPTION')` 且 `approved_at IS NULL` |
| `exceptionInvoiceCount` | `ap_invoice.status = 'EXCEPTION'` |
| `overdueOrders` | 未收齐且 `expected_date < current_date`，按逾期天数倒序取 5 |
| `riskyInvoices` | 状态 `VARIANCE` / `EXCEPTION`，按金额倒序取 5 |

> 口径说明：发票表状态值实际为 `REGISTERED / MATCHED / VARIANCE / EXCEPTION / APPROVED`（见 `19_ap.sql`），「待放行」= `VARIANCE` 或 `EXCEPTION` 且未放行。不要使用 `PRICE_VARIANCE`（那是行级 `ap_match` 的状态）。

**`GET /api/biz/purchase-orders?status=&keyword=&supplierCode=&limit=&offset=`**

```json
{ "items": [ {
  "id": 1, "poNo": "PO-20240101-001", "supplierCode": "S001", "supplierName": "供应商A",
  "orderDate": "2024-01-01", "expectedDate": "2024-01-20", "status": "APPROVED",
  "lineCount": 3, "totalQty": 300, "receivedQty": 120, "totalAmount": 45000,
  "createdByAgent": false
} ], "total": 128 }
```

- `keyword` 模糊匹配 `po_no` 或供应商名称（`ILIKE`）。
- `status` 为空表示全部。
- 排序：`order_date DESC, id DESC`。

**`GET /api/biz/purchase-orders/{id}`**

```json
{
  "head": { "...": "列表字段 + deptId / createdBy / createdAt" },
  "lines": [ {
    "id": 10, "lineNo": 1, "materialCode": "M001", "materialName": "物料A",
    "spec": "10*20", "unit": "件", "qty": 100, "receivedQty": 40,
    "openQty": 60, "unitPrice": 150, "amount": 15000
  } ],
  "receipts": [ {
    "id": 7, "grnNo": "GRN-20240105-007", "receiptDate": "2024-01-05",
    "warehouseName": "主仓", "status": "POSTED", "receivedQty": 40
  } ]
}
```

不可见或不存在统一返回 404。

**`GET /api/biz/receipts?status=&keyword=&limit=&offset=`**

```json
{ "items": [ {
  "id": 7, "grnNo": "GRN-20240105-007", "poNo": "PO-20240101-001",
  "supplierName": "供应商A", "receiptDate": "2024-01-05", "warehouseName": "主仓",
  "status": "POSTED", "receivedQty": 40, "receivedAmount": 6000, "createdByAgent": true
} ], "total": 32 }
```

**`GET /api/biz/receipts/{id}`**

```json
{ "head": { "...": "列表字段" },
  "lines": [ {
    "id": 21, "poLineId": 10, "materialCode": "M001", "materialName": "物料A",
    "unit": "件", "qty": 40, "batchNo": "B-20240105-1", "unitPrice": 150, "amount": 6000
  } ] }
```

**`GET /api/biz/stock/batches?keyword=&warehouseCode=&limit=`**

```json
{ "items": [ {
  "id": 5, "materialCode": "M001", "materialName": "物料A", "spec": "10*20", "unit": "件",
  "warehouseCode": "WH01", "warehouseName": "主仓", "batchNo": "B-20240105-1",
  "qtyOnHand": 40, "unitCost": 150, "amount": 6000,
  "inDate": "2024-01-05", "ageDays": 312, "lastMoveDate": "2024-03-01"
} ] }
```

- 只返回 `qty_on_hand > 0` 的批次，按金额倒序。

**`GET /api/biz/stock/movements?keyword=&moveType=&limit=`**

```json
{ "items": [ {
  "id": 99, "occurredAt": "2024-01-05T10:20:30Z", "materialCode": "M001",
  "materialName": "物料A", "warehouseName": "主仓", "moveType": "IN",
  "qty": 40, "unitCost": 150, "amount": 6000,
  "refType": "GRN", "refId": 7
} ] }
```

**`GET /api/biz/stock/summary`**

```json
{
  "batchCount": 120, "materialCount": 45, "totalQty": 9800, "totalAmount": 1234567.89,
  "slowMovingCount": 7,
  "warehouses": [ { "warehouseCode": "WH01", "warehouseName": "主仓", "qty": 8000, "amount": 1000000 } ]
}
```

`slowMovingCount` = 在库批次中库龄 ≥ 180 天的个数。

**`GET /api/biz/master/suppliers`、`GET /api/biz/master/warehouses`、`GET /api/biz/master/materials`**（三个独立端点）

```json
{ "items": [ { "id": 1, "code": "S001", "name": "供应商A" } ] }
```

- `materials` 额外返回 `spec`、`unit`，支持 `keyword`（编码或名称），上限 50 条。
- 三个接口只返回 `status = 'ACTIVE'` 的记录，**不做部门过滤**：主数据是参照数据，过滤会导致部门用户的采购单新建下拉为空；交易数据（订单、收货、库存）仍然逐表过滤 `dept_id`。

### 5.3 写入 API 契约

**`POST /api/biz/purchase-orders`**

```json
{
  "supplierId": 1,
  "orderDate": "2024-01-01",
  "expectedDate": "2024-01-20",
  "lines": [ { "materialId": 10, "qty": 100, "unitPrice": 150 } ]
}
```

服务端行为（`@Transactional`）：

1. 校验：至少一行；`qty > 0`；`unitPrice >= 0`；供应商与物料存在且 `ACTIVE`。
2. 取号：`SELECT nextval('erp.po_order_id_seq')` → `id`，`poNo = "PO-" + yyyyMMdd + "-" + id`。
3. 写 `po_order`：`status='DRAFT'`、`total_amount = sum(qty*unitPrice)`（保留 2 位）、`dept_id` 取当前用户部门、`created_by` 取用户 id、`created_by_agent=false`。
4. 批量写 `po_line`：`line_no` 从 1 递增，`amount = qty*unitPrice` 保留 2 位，`received_qty=0`。
5. 返回新建详情（同 `GET /api/biz/purchase-orders/{id}`，`receipts` 为空数组）。

`orderDate` 必填；`expectedDate` 可空。不发布领域事件。

**`POST /api/biz/purchase-orders/{id}/receipts`**

```json
{
  "receiptDate": "2024-01-05",
  "warehouseId": 1,
  "lines": [ { "poLineId": 10, "qty": 40, "batchNo": "B-20240105-1" } ]
}
```

服务端行为（`@Transactional`）：

1. 校验：采购单存在、状态 `APPROVED`、在当前用户数据范围内；否则 404 / 409。
2. 每一行：`poLineId` 必须属于该采购单；`qty > 0` 且 `qty <= qty - received_qty`；否则 422 并给出具体行号与可收数量。
3. 仓库必须存在且 `ACTIVE`。
4. 取号 `GRN-{yyyyMMdd}-{id}`，写 `grn_receipt`（`status='DRAFT'`、`created_by`、`created_by_agent=false`）。
5. 写 `grn_line`：`material_id`、`unit_price` 从对应 `po_line` 带出；`batchNo` 为空时自动生成 `B-{grnNo}-{lineNo}`。
6. **不更新 `po_line.received_qty`**：收货数量只在过账时由 `GrnPostService` 累加，保持单一写入点。
7. 返回新建收货单详情。

### 5.4 数据权限

`scope(user)`：`dataScope='all'` 返回 `null`（不加谓词）；`'dept'` 返回 `deptIds`。

- `deptIds` 为空时**一律返回空结果**（列表 `{items:[], total:0}`、详情 404、写入 404），与 `JdbcApInvoiceRepository.listHeads` 的现有做法一致。
- 各表过滤列：

| 数据 | 过滤列 |
|---|---|
| 采购订单 / 采购行 | `po_order.dept_id` |
| 收货单 / 收货行 | `grn_receipt.dept_id`（行经 `grn_id` 关联） |
| 批次库存 | `md_warehouse.dept_id`（`st_batch.warehouse_id` 关联） |
| 库存流水 | `md_warehouse.dept_id`（`st_batch` → `md_warehouse` 关联；无批次的流水对部门用户不可见） |
| 应付发票 / 暂估 | 沿用既有 `o.dept_id` |

- 新建采购单写入当前用户部门；没有部门（`dept_id` 为空）时仍允许创建，但该单据只对「全部数据权限」用户可见。这是有意行为，与 `po_order.dept_id` 可空一致。
- 所有越权访问返回 404 而不是 403，避免探测资源是否存在（沿用现有约定）。

### 5.5 错误映射

| 场景 | 状态码 | 响应体 |
|---|---|---|
| 未登录 | 401 | 空（现有 `HttpStatusEntryPoint`） |
| 资源不存在 / 不在数据范围 | 404 | `{ "message": "采购单不存在" }` |
| 状态不允许（非 DRAFT 审批、非 APPROVED 生成收货） | 409 | `{ "message": "..." }` |
| 参数或业务校验失败 | 422 | `{ "message": "第 2 行数量超过可收数量（可收 60）" }` |

统一在 Controller 用 `ResponseStatusException` 映射，与 `ApInvoiceController` 现有写法一致。

## 6. 测试策略

沿用现有测试形态，不引入测试数据库。

**后端**

| 测试 | 覆盖点 |
|---|---|
| `PoQueryServiceTest` | 列表筛选条件与参数顺序；`deptIds` 为空返回空；详情行映射；新建时金额与总额计算、编号规则、行号递增 |
| `GrnQueryServiceTest` | 非 APPROVED 采购单拒绝；超收数量拒绝并带行号；批次号自动生成；不写 `received_qty` |
| `StockQueryServiceTest` | 批次只返回在库；汇总口径；呆滞计数边界（179 / 180 天） |
| `MasterDataQueryServiceTest` | 只返回 ACTIVE；关键字过滤 |
| `BizWorkbenchServiceTest` | KPI 各口径的分支（有/无数据） |
| `BizPurchaseControllerTest`、`BizReceiptControllerTest`、`BizStockControllerTest` | 未登录 401；`dept` 用户把 `deptIds` 传给服务；404 / 409 / 422 映射 |

**前端**

- `npm run build` 必须通过。
- 浏览器手工验收（见第 8 节）。

**回归**

- `mvn -q test` 全绿（现有 127 个用例不受影响）。
- `python -m pytest` 不涉及，但不得修改 `agent-svc`。

## 7. 文件变更清单

**新增**

```
erp/erp-base/src/main/java/com/erp/base/master/MasterDataQueryService.java
erp/erp-trade/src/main/java/com/erp/trade/po/PoQueryService.java
erp/erp-trade/src/main/java/com/erp/trade/grn/GrnQueryService.java
erp/erp-stock/src/main/java/com/erp/stock/query/StockQueryService.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizScopeSupport.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizExceptionHandler.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizPurchaseController.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizReceiptController.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizStockController.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizMasterDataController.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizWorkbenchController.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizWorkbenchService.java
desktop/src/workbenchState.js
desktop/src/components/AgentDock.vue
desktop/src/components/CreatePurchaseOrderDialog.vue
desktop/src/components/CreateReceiptDialog.vue
desktop/src/views/WorkbenchView.vue
desktop/src/views/PurchaseOrderView.vue
desktop/src/views/ReceiptView.vue
desktop/src/views/InventoryView.vue
```

**修改**

```
erp/erp-base/pom.xml                 补 spring-boot-starter-jdbc 与 test 依赖
desktop/src/App.vue                  重写外壳（左栏 5 项 + 分栏 + 弹层）
desktop/src/api.js                   新增 13 个 biz 接口函数
desktop/src/views/ApView.vue         根布局改为填充式，逻辑不动
desktop/src/views/ChatView.vue       新增 compact prop 与紧凑样式
desktop/src/views/AssistantView.vue  新增 compact prop 与紧凑样式
desktop/src/views/TrackView.vue      新增 compact + prefill prop
desktop/src/styles/theme.css         补充业务区与停靠栏的共享样式变量/类
README.md                            更新界面结构与功能表
docs/architecture.md                 更新桌面端章节
```

**新增测试**

```
erp/erp-trade/src/test/java/com/erp/trade/po/PoQueryServiceTest.java
erp/erp-trade/src/test/java/com/erp/trade/grn/GrnQueryServiceTest.java
erp/erp-stock/src/test/java/com/erp/stock/query/StockQueryServiceTest.java
erp/erp-base/src/test/java/com/erp/base/master/MasterDataQueryServiceTest.java
erp/erp-admin/src/test/java/com/erp/admin/biz/BizWorkbenchServiceTest.java
erp/erp-admin/src/test/java/com/erp/admin/biz/BizPurchaseControllerTest.java
erp/erp-admin/src/test/java/com/erp/admin/biz/BizReceiptControllerTest.java
erp/erp-admin/src/test/java/com/erp/admin/biz/BizStockControllerTest.java
```

## 8. 验收标准

1. 登录后默认进入工作台，6 个 KPI 与两条待办列表有真实数据；点击待办能跳到对应业务详情。
2. 左栏只有 5 个业务入口；找不到任何「整页 AI 页签」。
3. 右栏默认 400px 常驻；折叠后业务区占满；展宽后不超过 60% 且不超过 760px；三个页签切换不丢失对话内容。
4. 新建采购单：填写 2 行 → 提交 → 列表出现新单（状态 DRAFT）→ 审批 → 状态变 APPROVED；`dept` 用户创建的单据，另一个部门的 `dept` 用户看不到。
5. 从采购单生成收货单：可收行数量正确带出；提交后列表出现 DRAFT 收货单 → 过账 → 状态 POSTED → 采购单已收数量与库存批次同步增加。
6. 库存页能查到上一步入库的批次（数量、库龄、金额正确）；流水页能查到对应 IN 记录。
7. 应付页在中间区正常显示列表、详情、放行与暂估功能，与重构前行为一致。
8. 「问 Agent」：在采购单详情点击后，右栏切到追踪页签且单号已填入输入框，未自动提交。
9. 全屏弹层能正常打开单据录入 / 对话录入 / 供应商风险，功能与重构前一致。
10. `mvn -q test` 与 `npm run build` 均通过；浏览器控制台无报错。

## 9. 风险与权衡

| 风险 | 处理 |
|---|---|
| 400px 宽度下 Agent 结果表格列过多 | 表格外层横向滚动；提供展宽按钮；不压缩字号 |
| `ApView` 从居中页改为填充式后表格过宽 | 保留表格列宽与横向滚动，不重排列定义 |
| 新建采购单绕过 Agent 写通道，是否破坏「写操作不交给模型」原则 | 不破坏：人工新建是传统 ERP 的正常能力；Agent 仍然没有业务表写权限，仍只能产生待确认动作 |
| 单号取号使用 `nextval`，事务回滚会产生号段空洞 | 可接受；ERP 单号本就允许不连续，且避免了并发唯一冲突 |
| 部门用户主数据下拉为空 | 主数据接口不做部门过滤，交易数据照常过滤 |
| 跨组件联动引入隐式状态 | 收敛到一个 12 行的模块级 reactive 对象，不做全局 store |
