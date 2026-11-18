# RBAC、敏感操作审批与审计台设计

## Context

当前 `admin` / `buyer` 两个角色只在数据范围上有差别，接口层没有真正的权限校验，导致角色分工不可见：

- 角色表只有 `role_key` 和 `data_scope`（[15_rbac.sql](../../deploy/initdb/15_rbac.sql)），没有权限码表；`buyer` 绑定部门 1、2，`admin` 为全量。
- Spring Security 只要求登录（[SecurityConfig.java](../../erp/erp-admin/src/main/java/com/erp/admin/security/SecurityConfig.java#L45-L48)），任何登录用户都能调用写接口。
- 敏感接口既没有角色校验，也没有操作人身份，审计无法归因：
  - 采购单审批 `POST /api/po/{id}/approve`（[PoApproveController.java](../../erp/erp-trade/src/main/java/com/erp/trade/po/PoApproveController.java#L20-L24)）
  - 收货单过账 `POST /api/grn/{id}/post`（[GrnPostController.java](../../erp/erp-trade/src/main/java/com/erp/trade/grn/GrnPostController.java#L20-L24)）
  - 应付发票放行 `POST /api/ap/invoices/{id}/approve`（[ApInvoiceController.java](../../erp/erp-admin/src/main/java/com/erp/admin/ap/ApInvoiceController.java#L89-L98)）
- 已有可复用的 HITL 基础：
  - `erp.agent_tool_call.risk_level` 已区分 `READ / DRAFT / WRITE`（[14_audit.sql](../../deploy/initdb/14_audit.sql#L16-L30)）
  - `erp.agent_action` 已有 `pending / approved / rejected` 与 `approved_by`（[14_audit.sql](../../deploy/initdb/14_audit.sql#L34-L44)）
  - 单据录入的「待确认动作」已实现申请-确认-执行闭环（[DocEntryService.java](../../erp/erp-agent-gateway/src/main/java/com/erp/agent/entry/DocEntryService.java#L42-L117)）
  - Agent / MCP 目前只有 `READ` 与 `DRAFT`，没有 `WRITE` 工具（[agent-svc/app/mcp/tools.py](../../agent-svc/app/mcp/tools.py#L29-L35)）
- 审计查询目前只对内（[AgentAuditController.java](../../erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditController.java#L82-L88)），没有面向 admin 的只读接口，也没有 admin 页面。

目标：让 `buyer` 拥有「全部模块的读 + 草稿类写」，敏感写操作统一由 `admin` 审批；admin 有一个管理中心，能处理审批、查看工具调用和各用户的读写记录。

## 非目标

- 不做通用 ABAC / 属性权限引擎，权限码 + 角色映射足够。
- 不做多级审批链、会签、代理审批（可在后续阶段扩展）。
- 不开放前端可视化权限编辑器，权限矩阵先由 SQL 种子维护。
- 不改变 Agent 只读、MCP 只出草稿的现有边界。

## 角色与权限模型

### 权限等级

沿用 `READ / DRAFT / WRITE`，通过权限表上的两个布尔字段表达管控方式：

| 字段 | 含义 |
|---|---|
| `risk_level` | `READ` / `DRAFT` / `WRITE` |
| `approval_required` | true 时 `buyer` 只能发起审批，不能直接执行 |
| `admin_only` | true 时仅 `admin` 可用，不进入审批队列 |

- `READ`：所有角色可读，但必须叠加现有 `data_scope`，敏感字段做脱敏。
- `DRAFT`：草稿类写入，`buyer` 可直接执行并落审计。
- `WRITE + approval_required`：`buyer` 提交审批，`admin` 通过后执行；`admin` 也可直接执行（记审计）。
- `WRITE + admin_only`：仅 `admin`，例如权限管理、高风险复核。

### 权限码与现有接口映射

| 权限码 | 风险 | buyer | admin | 现有入口 |
|---|---|---|---|---|
| `po.read` | READ | 本部门 | 全部 | `GET /api/biz/purchase-orders*` |
| `po.create` | DRAFT | 直接 | 直接 | `POST /api/biz/purchase-orders` |
| `po.approve` | WRITE（需审批） | 申请 | 直接 | `POST /api/po/{id}/approve` |
| `grn.read` | READ | 本部门 | 全部 | `GET /api/biz/receipts*` |
| `grn.create_draft` | DRAFT | 直接 | 直接 | `POST /api/biz/purchase-orders/{id}/receipts` |
| `grn.post` | WRITE（需审批） | 申请 | 直接 | `POST /api/grn/{id}/post` |
| `inventory.read` | READ | 本部门 | 全部 | `GET /api/biz/stock/*` |
| `inventory.adjust` | WRITE（需审批） | 申请 | 直接 | 预留 |
| `ap.invoice.read` | READ | 本部门 | 全部 | `GET /api/ap/invoices*` |
| `ap.invoice.create` | DRAFT | 直接 | 直接 | `POST /api/ap/invoices` |
| `ap.invoice.release` | WRITE（需审批） | 申请 | 直接 | `POST /api/ap/invoices/{id}/approve` |
| `ap.accrual.generate` | WRITE（需审批） | 申请 | 直接 | `POST /api/ap/accruals/generate` |
| `entry.draft.confirm` | DRAFT | 直接 | 直接 | `POST /api/agent/entry/actions/{id}/approve` |
| `supplier.risk.read` | READ | 按报告可见性 | 全部 | `GET /api/agent/supplier/risk/*` |
| `supplier.risk.review` | WRITE（admin_only） | 禁止 | 直接 | `POST /api/agent/supplier/review*` |
| `agent.ask` / `agent.track` | READ | 本部门 | 全部 | `/api/agent/chat`、`/api/agent/track` |
| `agent.entry.draft` | DRAFT | 直接 | 直接 | `/api/agent/entry/*` |
| `approval.request` | DRAFT | 直接 | 直接 | 新增 |
| `approval.decide` | WRITE（admin_only） | 禁止 | 直接 | 新增 |
| `audit.read` | READ（admin_only） | 禁止 | 直接 | 新增 |
| `rbac.manage` | WRITE（admin_only） | 禁止 | 直接 | 后续 |

说明：

- 「buyer 有读的全部权限」指所有业务模块可读，但行级仍受 `data_scope` 约束，成本、报价、供应商银行信息等敏感字段单独脱敏；对外导出全量价格类查询单独记审计，必要时再升级为审批。
- 权限同时覆盖 UI、Agent、MCP 三条入口。MCP 的 principal 已按 API Key 换出用户身份（[McpPrincipalController.java](../../erp/erp-admin/src/main/java/com/erp/admin/security/McpPrincipalController.java)），权限判定复用同一套。

### 数据模型

```sql
CREATE TABLE erp.sys_permission (
  code              varchar(64) PRIMARY KEY,
  name              varchar(64) NOT NULL,
  module            varchar(32) NOT NULL,
  risk_level        varchar(8)  NOT NULL CHECK (risk_level IN ('READ','DRAFT','WRITE')),
  approval_required boolean     NOT NULL DEFAULT false,
  admin_only        boolean     NOT NULL DEFAULT false,
  created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE erp.sys_role_permission (
  role_id         bigint      NOT NULL REFERENCES erp.sys_role(role_id),
  permission_code varchar(64) NOT NULL REFERENCES erp.sys_permission(code),
  PRIMARY KEY (role_id, permission_code)
);
```

角色种子：

- `admin`：全部权限（`approval.decide`、`audit.read`、`rbac.manage` 仅 admin）。
- `buyer`：全部 `READ` + `DRAFT` + `approval.request`，不含任何 `approval_required` 或 `admin_only` 的 `WRITE`。

### 鉴权落点

- JWT 保持只放身份，不把权限固化进 token；每次调用时由 `PermissionService` 从数据库装载权限。
- 在 `erp-common` 定义 `@RequirePermission(code)`，`erp-admin` 的 `PermissionAspect` 统一做两件事：校验当前用户是否拥有权限码、写 `biz_operation_log`。注解可跨模块使用，`erp-trade`、`erp-ap` 的控制器与 `erp-admin` 同属一个 Spring 上下文，直接标注即可生效。
- 数据范围仍由 `DataScopeResolver` 负责，权限与数据范围是「与」关系。
- 前端隐藏按钮只作体验优化，安全边界始终在 BFF。登录响应携带 `roles` 与 `permissions`，供导航与按钮显隐使用。

## 敏感操作审批

### 审批请求模型

新增独立审批表，不复用 `agent_action`（后者 `run_id` 非空，属于 Agent 草稿确认场景）：

```sql
CREATE TABLE erp.approval_request (
  id               bigserial PRIMARY KEY,
  source           varchar(8)  NOT NULL CHECK (source IN ('ui','agent','mcp')),
  permission_code  varchar(64) NOT NULL REFERENCES erp.sys_permission(code),
  action_type      varchar(64) NOT NULL,             -- approve_po / post_grn / release_invoice ...
  target_type      varchar(32) NOT NULL,             -- po / grn / ap_invoice / stock
  target_id        varchar(64),
  payload          jsonb       NOT NULL,             -- 执行时按这份不可变快照执行
  payload_digest   text,
  reason           text,
  status           varchar(16) NOT NULL DEFAULT 'pending',
  requested_by     bigint      NOT NULL,
  decided_by       bigint,
  decided_at       timestamptz,
  decision_note    text,
  executed_at      timestamptz,
  execution_result jsonb,
  error            text,
  created_at       timestamptz NOT NULL DEFAULT now(),
  expires_at       timestamptz,
  CONSTRAINT ck_approval_status CHECK (status IN
    ('pending','approved','rejected','expired','executing','executed','failed'))
);

CREATE INDEX idx_approval_status ON erp.approval_request (status, created_at);
CREATE INDEX idx_approval_requester ON erp.approval_request (requested_by, created_at);
```

状态机：

```
pending ──approve──> approved ──execute──> executing ──> executed
   │                    │                        └──────> failed
   ├──reject──> rejected
   └──timeout─> expired
```

规则：

- **四眼原则**：`requested_by = decided_by` 时拒绝审批，返回 409。
- **审批先于执行**：敏感动作不允许「先执行再通知」。`buyer` 调用 L2 接口直接 403；只能 `POST /api/approvals` 生成请求。
- **执行使用请求快照**：审批通过后按 `payload` 执行，不再接收申请人二次提交的同名参数；执行前重新校验目标单据状态与数据范围。
- **幂等与并发**：审批与执行均对请求行 `SELECT ... FOR UPDATE`；重复审批/重复执行返回 409。
- **过期**：默认 48 小时未处理转 `expired`，可配置；过期请求不可再执行。
- **证据完整**：审批结论、理由、审批人、执行结果全部留痕。

### 执行入口

- 新增 `ApprovalExecutionService`，按 `action_type` 调用对应领域服务（`PoApproveService`、`GrnPostService`、`ApInvoiceService`、`ApAccrualService`），作为唯一执行通道。
- `admin` 在管理中心审批通过后触发执行；执行使用审批人身份，并记录 `approval_id`。
- Agent / MCP 未来若新增 `WRITE` 工具，只能调用内部接口创建 `approval_request`，不能直接执行。

### 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/api/approvals` | `approval.request` | buyer 发起敏感操作申请 |
| GET | `/api/approvals/mine` | `approval.request` | 我的申请与状态 |
| GET | `/api/admin/approvals` | `audit.read` | admin 待审批列表，支持状态/人/时间筛选 |
| GET | `/api/admin/approvals/{id}` | `audit.read` | 审批详情（payload、目标单据、申请人） |
| POST | `/api/admin/approvals/{id}/approve` | `approval.decide` | 审批并执行 |
| POST | `/api/admin/approvals/{id}/reject` | `approval.decide` | 驳回并填写理由 |
| GET | `/api/admin/audit/tool-calls` | `audit.read` | 工具调用审计查询 |
| GET | `/api/admin/audit/operations` | `audit.read` | 用户读写记录查询 |
| GET | `/api/admin/audit/runs/{runId}` | `audit.read` | 单次 Agent 运行明细 |

## 审计

### 数据来源

- Agent 侧：沿用 `erp.agent_run` + `erp.agent_tool_call`，已有 `risk_level`、参数、耗时、结果摘要、`ok`。目前只写不查，需新增 admin 只读接口。
- UI / API 侧：新增 `erp.biz_operation_log`，记录谁通过哪个权限做了什么事：

```sql
CREATE TABLE erp.biz_operation_log (
  id              bigserial PRIMARY KEY,
  user_id         bigint      NOT NULL,
  source          varchar(8)  NOT NULL CHECK (source IN ('ui','agent','mcp')),
  permission_code varchar(64) NOT NULL,
  operation       varchar(64) NOT NULL,
  target_type     varchar(32),
  target_id       varchar(64),
  params          jsonb,          -- 脱敏后参数或摘要
  result_status   varchar(16) NOT NULL,
  error           text,
  approval_id     bigint,
  run_id          uuid,
  created_at      timestamptz NOT NULL DEFAULT now()
);
```

写入方式：对标注了权限注解的控制器方法做 AOP，写操作全部记录；读操作只记录敏感读（导出、全量价格、供应商风险等），避免把普通列表浏览放大成海量日志。

### 约束

- 审计表只允许 INSERT，不提供更新/删除接口；数据库账号可进一步收回 UPDATE/DELETE 权限。
- 参数中的密码、密钥、银行账号等做脱敏后再入库。
- 审计记录与 `run_id` / `approval_id` 关联，可从审批反查到工具调用。

## Admin 管理中心

前端在左侧导航新增「管理中心」（`06`），仅当登录响应包含 admin 权限时显示；登录响应新增 `roles`、`permissions` 字段（[AuthController.java](../../erp/erp-admin/src/main/java/com/erp/admin/security/AuthController.java#L38-L60)）。

三个页签：

1. **待审批**：`approval_request` 队列。列表展示申请人、权限/动作、目标单据、状态、等待时长；展开可查看请求快照与执行结果；支持通过（执行）与驳回（必填理由）。草稿确认类动作（`entry.draft.confirm`）仍由录入人自行处理，不进入该队列。顶部显示待办数量徽标。
2. **工具调用**：按用户、风险级别、工具名、成功与否筛选 `agent_tool_call`；展开行查看参数 JSON 与 run 信息。
3. **读写记录**：按用户、权限码、结果状态筛选 `biz_operation_log`；展开行查看脱敏后的参数；写操作显示 `approval_id`。

buyer 侧体验调整：采购单「审批」、收货单「过账」、发票「放行」、应计「生成」等按钮改为「申请审批」；提交后列表与详情回显「审批中 #id」并禁用重复提交；审批结果主动通知列为后续增强。

## 边界与风险

- **审批疲劳**：只对 `WRITE + approval_required` 走审批；可配置金额阈值（低于阈值 buyer 直接执行但仍记审计）。批量审批与 48h 过期避免队列堆积。
- **单 admin 场景**：admin 自己发起的 L2 操作无法满足四眼原则。建议 admin 直接执行并强留痕；若要求双人复核，需要再引入 `approver` 角色。
- **状态竞争**：审批通过时目标单据可能已被其他操作改变；执行失败置 `failed` 并保留原因，要求重新发起。
- **权限与数据范围叠加**：审批人必须具备目标单据的数据范围；admin 默认全量。
- **入口一致性**：UI、Agent、MCP 共用同一权限判定；禁止在 Agent 提示词或前端实现安全规则。
- **审计成本**：读日志只记录敏感读；写日志异步落库，失败降级为告警日志但不阻断业务。

## 实施阶段

1. **权限基座**：`sys_permission` / `sys_role_permission` 建表与种子；JWT 过滤器装载 authorities；`@PreAuthorize` 覆盖全部写接口；登录返回 roles/permissions；前端按权限隐藏/改写按钮。先保证 buyer 调 L2 接口 403。
2. **审批闭环**：`approval_request` 建表；`POST /api/approvals`；Admin 待审批列表与审批/驳回；`ApprovalExecutionService` 执行 L2 动作；四眼原则、幂等、过期、单据状态复核；buyer 单据上的「审批中」状态。
3. **审计台**：`biz_operation_log` 与 AOP；admin 审计查询接口；管理中心「工具调用」「读写记录」两个页签；待办徽标与通知。

## 验收标准

- `buyer` 在数据范围内可读全部业务模块；调用 `POST /api/po/{id}/approve`、`POST /api/grn/{id}/post`、`POST /api/ap/invoices/{id}/approve` 返回 403。
- `buyer` 发起审批后生成 `pending` 请求；admin 通过后业务动作只执行一次，重复审批/执行返回 409。
- 申请人自审返回 409；过期请求不可执行；目标单据状态变化导致执行失败时请求置 `failed` 并保留原因。
- 每次写操作都能在 `biz_operation_log` 查到操作人、来源、权限码、目标单据与审批号；Agent 工具调用可在管理中心按用户与风险级别查到。
- 单据录入「待确认动作」、MCP `DRAFT` 工具、供应商风险现有流程不回归。

## 已落地的默认决策

- 第一版不做金额阈值：所有 `WRITE + approval_required` 动作都走审批。
- 单 admin 场景：admin 直接执行 L2 动作并强审计；admin 若已拥有目标权限，不再允许发起审批，避免出现无法审批的孤儿请求。
- 读日志范围：只记录带 `@RequirePermission` 的接口（敏感读与全部写），普通列表浏览不落日志。
- 审批超时：默认 48 小时，超时置为 `expired` 且不可执行。
- 审批执行按请求快照执行，不接收申请人二次提交的新参数。
- 以上默认决策已确认。

## 后续增强

- 金额阈值与按单据类型分级审批。
- 审批结果主动通知（顶部/Agent 停靠栏）与待办角标自动刷新。
- 审计记录导出、按 run 下钻的独立详情页。
- 批量审批与代理审批。
