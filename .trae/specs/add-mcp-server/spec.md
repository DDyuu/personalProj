# M2 MCP Server（能力出口 + 扩展契约）Spec

## Why

M1 已把「语义视图 + SQL 守卫 + 行级权限注入 + 审计」压实为唯一读通道。M2 要把这套能力以标准 MCP 协议对外暴露一份，让任意 Agent 宿主（Claude Desktop、IDE Agent、自研 LangGraph）都能安全取数，同时不新增任何绕过守卫的入口。这是项目「AI 技术广度」的关键展示点：MCP 不是锦上添花，而是把已有安全边界标准化。

## What Changes

- 在 `agent-svc` 内以 ASGI 子应用挂载 MCP Server 到 `/mcp`，Streamable HTTP、stateless，不新建容器/进程。
- 新增 MCP 专用 API Key 认证：`erp_` + 32 hex，库里只存 SHA-256 摘要；Python 不持凭证表读权限，交给 Java `POST /internal/agent/mcp-principal` 换 principal。
- 暴露 **4 个 tool**：`query_semantic`(READ)、`get_purchase_order`(READ)、`get_inventory_batches`(READ)、`create_receipt_draft`(DRAFT)。
- 暴露 **4 个静态 resource + 1 个 resource template**：`erp://catalog/tables`、`erp://catalog/metrics`、`erp://audit/runs`、`erp://contract/tools`，以及模板 `erp://report/attribution/{report_id}`（M3 占位）。
- 每次 tool 调用落一条 `agent_run(mode='mcp')` + 一条 `agent_tool_call`。
- **BREAKING 无**。既有 `/chat` 链路、既有测试语义不变。

## Impact

- Affected specs：`docs/superpowers/specs/2026-11-10-erp-agent-platform-design.md` 第 9 节（MCP）。
- Affected code：
  - Java：`erp-admin`（`ApiKeyMapper`、`McpPrincipalController`）、`erp-agent-gateway`（`AgentAuditRepository`、`JdbcAgentAuditRepository`、`AgentAuditService`、`AgentAuditController`、新增 `AgentActionController`）。
  - Python：`agent-svc/app/mcp/*`（新增包）、`app/config.py`、`app/semantic/catalog.py`、`app/main.py`、`pyproject.toml`、`Dockerfile`。
  - SQL：`deploy/initdb/16_api_key.sql`。
- 依赖：`mcp>=1.9,<2`（Python 官方 SDK）。不引入社区 PostgreSQL MCP Server。

## ADDED Requirements

### Requirement: MCP 协议出口

系统 SHALL 在 `http://127.0.0.1:8000/mcp` 提供符合 MCP Streamable HTTP 的端点，`initialize` 返回 `serverInfo.name = erp-mcp`。

#### Scenario: 携带有效 Key 完成握手
- **WHEN** 客户端以 `Authorization: Bearer erp_demo_buyer_key_0001` 调用 `initialize`
- **THEN** 返回 200，`serverInfo.name` 为 `erp-mcp`
- **AND** `tools/list` 返回且仅返回 4 个工具
- **AND** `resources/list` 返回 4 个静态资源；`resources/templates/list` 返回 1 个资源模板 `erp://report/attribution/{report_id}`

#### Scenario: 无 Key 或错误 Key
- **WHEN** 请求不带 Key
- **THEN** 中间件直接返回 401 JSON，不进入协议层
- **WHEN** Key 不存在或 `status='1'`
- **THEN** 返回 401

### Requirement: MCP 身份由 Java 裁决

系统 SHALL 由 Java 校验 API Key 并解析出 `userId / userName / deptIds / dataScope`，Python 侧不直接读取 `erp.sys_api_key`。

#### Scenario: Key 换 principal
- **WHEN** Python 向 `POST /internal/agent/mcp-principal` 提交 Key
- **THEN** Java 用 `sha256(key)` 查 `erp.sys_api_key`（`status='0'` 且用户未删除未停用）
- **AND** 复用 `DataScopeResolver` 返回 principal
- **AND** 更新 `last_used_at`
- **AND** 结果在 Python 侧按 `sha256(key)` 缓存 60 秒

#### Scenario: 内部令牌错误
- **WHEN** `X-ERP-Internal-Token` 不匹配
- **THEN** 返回 403，且不查询 Key 表

### Requirement: 只读查询必须复用唯一安全链路

所有 READ 工具 SHALL 依次经过 `build_semantic_query → validate_sql → apply_scope → execute`，不接受调用方传入 SQL。

#### Scenario: 行级权限注入
- **WHEN** `dataScope='dept'` 的用户查询 `v_inventory_batch`
- **THEN** 最终 SQL 含 `dept_id IN (1, 2)`
- **WHEN** `dataScope='all'` 的用户执行同一查询
- **THEN** SQL 不含 `dept_id IN`

#### Scenario: 视图无行级谓词列
- **WHEN** 受限用户查询 `v_supplier_perf`（`row_scope_column` 为 NULL）
- **THEN** 报错「需要全量数据权限」，不返回数据

### Requirement: 敏感列硬拒绝

标为 `is_sensitive=true` 的列（`v_purchase_order.total_amount`、`v_inventory_batch.amount`）SHALL 不出现在 `columns`、`filters.column`、`order_by` 中；`columns` 省略时展开为全部非敏感列，绝不 `SELECT *`。

#### Scenario: 显式请求敏感列
- **WHEN** 调用 `query_semantic(view="v_inventory_batch", columns=["amount"])`
- **THEN** 报错「敏感列不允许访问：amount」，不执行 SQL

#### Scenario: 默认列展开
- **WHEN** 调用 `query_semantic` 不传 `columns`
- **THEN** SQL 的 SELECT 列表不含任何敏感列

### Requirement: DRAFT 只写待确认动作

`create_receipt_draft` SHALL 只写 `erp.agent_action(status='pending')`，绝不触碰 `erp.grn_receipt` / `erp.grn_line`。

#### Scenario: 生成收货草稿
- **WHEN** 调用 `create_receipt_draft(po_no=..., lines=[...])`
- **THEN** `erp.agent_action` 新增一行 `status='pending'`
- **AND** `erp.grn_receipt` 行数不变
- **AND** 返回 `{action_id, status: "pending", message: "需人工审批..."}`

### Requirement: 审计无旁路

每次 tool 调用 SHALL 产生一条 `agent_run(mode='mcp')` 与一条 `agent_tool_call`，风险等级由 Java `ToolRiskRegistry` 推导。

#### Scenario: 一次调用一条 run
- **WHEN** 调用任意 tool
- **THEN** `erp.agent_run` 新增 `mode='mcp'` 行
- **AND** `erp.agent_tool_call` 新增对应记录，`create_receipt_draft` 的 `risk_level='DRAFT'`
- **AND** READ 工具审计失败不阻断查询；DRAFT 的 `start_run` 失败必须中止

### Requirement: 资源只读且不越权

资源 SHALL 只暴露非敏感列；`erp://audit/runs` 只查当前 Key 对应用户，不接受调用方传 `userId`。

#### Scenario: 字典资源
- **WHEN** 读取 `erp://catalog/tables`
- **THEN** 返回列清单中不含 `amount` / `total_amount`

#### Scenario: 契约资源
- **WHEN** 读取 `erp://contract/tools`
- **THEN** 工具集合与 `TOOL_RISK` 完全一致，风险等级只出现 `READ` 与 `DRAFT`

### Requirement: 不注册 WRITE 工具

MCP SHALL NOT 注册任何 WRITE 风险工具；`TOOL_RISK` 中不得出现 `WRITE`。

#### Scenario: 工具清单校验
- **WHEN** 检查 `TOOL_RISK`
- **THEN** 键集合为上述 4 个工具名，值集合为 `{"READ", "DRAFT"}`

## MODIFIED Requirements

### Requirement: 审计仓库

`AgentAuditRepository` SHALL 新增 `insertAction(UUID, String, String)` 与 `findRuns(Long, int)`；`AgentAuditController` SHALL 新增 `GET /internal/agent/runs`（需内部令牌，`limit` 上限 100）。

## REMOVED Requirements

无。
