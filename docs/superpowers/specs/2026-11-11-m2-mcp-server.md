# M2：MCP Server（能力出口 + 扩展契约）Spec

> 对应设计文档第 9 节。M1 已交付：语义层、SQL 守卫、行级权限注入、RBAC/JWT、BFF、审计落库。

**Goal:** 把 M1 已经压实的「语义层 + 权限 + 审计」以标准 MCP 协议对外暴露一份能力，同时不新增任何绕过守卫的入口。

**Architecture:** MCP Server 作为 `agent-svc` 内的 ASGI 子应用挂载在 `/mcp`，复用现有 `validate_sql` / `apply_scope` / `execute`；身份用 MCP 专用 API Key，由 Java 侧校验并解析 principal；DRAFT 只写 `erp.agent_action`，业务表仍由 Java 独占写入。

**Tech Stack:** Python 3.12 + FastAPI + `mcp`（官方 SDK，FastMCP）+ httpx；Java 17 + Spring Boot 3.3.5 + JdbcTemplate + pgcrypto。

---

## 1. 范围

### 1.1 本里程碑交付

| 项 | 内容 |
| --- | --- |
| 能力出口 | 4 个 MCP tool + 5 个 MCP resource，Streamable HTTP 传输 |
| 身份 | MCP 专用 API Key（`erp_...`），Java 侧 SHA-256 摘要校验 |
| 审计 | 每次 tool 调用落 `agent_run(mode='mcp')` + `agent_tool_call` |
| 扩展契约 | `erp://contract/tools` 机器可读契约资源 |
| 安全 | 敏感列拒绝、未知视图/列拒绝、行级权限注入、limit 上限 |

### 1.2 明确不做

- 不实现 MCP Client（M3 的制度知识库接入）。
- 不实现归因报告内容（M3），`erp://report/attribution/{id}` 本里程碑返回 `available=false`。
- 不引入社区 PostgreSQL MCP Server（spec 9.4 明确禁止）。
- 不新建独立容器/进程。
- 不做 Key 管理界面，密钥通过 SQL 预置 + `status` 字段吊销。

---

## 2. 关键决策

### D1：MCP Server 放在 `agent-svc`，不新建进程

读通道（`guard` / `scope` / `executor`）已经在 Python 内。放到 Java 会需要第二套 SQL 安全实现，直接违反 spec 9.4「语义层执行器必须自研且唯一」。

### D2：传输用 Streamable HTTP，挂载 `/mcp`

```python
FastMCP("erp-mcp", stateless_http=True, streamable_http_path="/")
app.mount("/mcp", PrincipalAuthMiddleware(mcp.streamable_http_app()))
```

`streamable_http_path="/"` 是必须的：默认值是 `/mcp`，再挂到 `/mcp` 会变成 `/mcp/mcp`。

### D3：MCP 用专用 API Key，不复用登录 JWT

登录 JWT 是给「人 + 桌面客户端」用的，MCP 是「Agent 宿主 ↔ 服务」的长期凭证，两者生命周期不同，混用会让吊销与轮换都变难。

凭证设计：

| 项 | 规则 |
| --- | --- |
| 格式 | `erp_` + 32 位十六进制，例如 `erp_demo_buyer_key_0001` |
| 存储 | 只存 `sha256(key)` 到 `erp.sys_api_key.key_hash`，不存明文 |
| 传递 | `Authorization: Bearer <key>`，兼容 MCP 客户端；同时接受 `X-ERP-Api-Key` |
| 校验 | Python 不碰凭证表，把 key 交给 Java `POST /internal/agent/mcp-principal` 换取 principal |
| 吊销 | `UPDATE erp.sys_api_key SET status='1' WHERE name=?`，60 秒缓存内失效 |
| 轮换 | 新插入一行，旧行置 `status='1'`，不覆盖历史 |

为什么不让 Python 直接查 `erp.sys_api_key`：M1 定的边界是 `erp_agent_ro` 只能读 `sem`。为一张凭证表新开一个数据库账号，是把「一条读通道」拆成两条，不划算。让 Java 做唯一凭证裁判，权限解析也天然复用 `DataScopeResolver`。

### D4：审计 = 一次 tool 调用 = 一个 run

MCP 是无状态协议，没有会话概念，因此每次 tool 调用：

1. `POST /internal/agent/runs`，`mode='mcp'`
2. 执行工具
3. `POST /internal/agent/tool-calls`，成功/失败都记录

`erp.agent_run.ck_run_mode` 已允许 `mcp`，无需改表。

### D5：敏感列为硬拒绝

`meta.column_catalog.is_sensitive=true` 的列（当前是 `v_purchase_order.total_amount`、`v_inventory_batch.amount`）：

- 不允许出现在 `columns` / `order_by` / `filters.column`
- `columns` 省略时，默认展开为**非敏感列**，绝不 `SELECT *`

这与 NL2SQL 侧「敏感列不进入 schema」同一条口径。

### D6：DRAFT 只写待确认动作

`create_receipt_draft` 不碰 `erp.grn_receipt` / `erp.grn_line`，只通过 Java `POST /internal/agent/actions` 写一条：

```sql
INSERT INTO erp.agent_action (run_id, action_type, payload, status)
VALUES (?::uuid, 'create_receipt_draft', ?::jsonb, 'pending')
RETURNING id
```

返回值明确写「需人工审批后才会写入业务数据」。

### D7：扩展契约由注册表生成

`TOOL_RISK` 是唯一工具清单，`erp://contract/tools` 直接由它生成，避免文档与实现漂移。

### D8：不做 WRITE

MCP 不注册任何 WRITE 工具。Java `ToolRiskRegistry` 已把 `post_receipt` / `approve_po` / `adjust_stock` 归为 WRITE，任何新增 WRITE 工具都会被 `AgentAuditService.recordToolCall` 拒绝记录，这是第二道保险。

---

## 3. 能力清单

### 3.1 Tools

| 名称 | 风险 | 参数 | 返回 |
| --- | --- | --- | --- |
| `query_semantic` | READ | `view`, `filters[]`, `columns[]`, `order_by`, `limit=100` | `view/sql/columns/rows/truncated` |
| `get_purchase_order` | READ | `po_no` | 采购单头（不含金额） |
| `get_inventory_batches` | READ | `material_code` | 在库批次（不含金额） |
| `create_receipt_draft` | DRAFT | `po_no`, `receipt_date`, `lines[]`, `note` | `action_id/status/message` |

`filters` 元素结构：`{"column": "...", "op": "=|!=|>|>=|<|<=|like|in", "value": ...}`，最多 8 个。

### 3.2 Resources

| URI | 内容 |
| --- | --- |
| `erp://catalog/tables` | 表目录 + 非敏感列（含中文名、同义词、单位） |
| `erp://catalog/metrics` | 指标口径（code / 中文名 / 口径说明） |
| `erp://report/attribution/{report_id}` | M3 占位：`{"available": false, "reason": "..."}` |
| `erp://audit/runs` | 当前 Key 对应用户最近 20 次 run |
| `erp://contract/tools` | 工具契约：名称、风险等级、资源清单 |

### 3.3 演示密钥（仅本地/演示环境）

| Key | 绑定用户 | 数据范围 |
| --- | --- | --- |
| `erp_demo_admin_key_0001` | `admin`（user_id=1） | `all` |
| `erp_demo_buyer_key_0001` | `buyer`（user_id=2） | `dept`（部门 1、2） |

生产/公网环境必须在初始化后立即吊销这两把 Key。

---

## 4. 文件清单

### 4.1 新建（Python）

| 文件 | 职责 |
| --- | --- |
| `agent-svc/app/mcp/__init__.py` | 空包标记 |
| `agent-svc/app/mcp/principal.py` | API Key 摘取、Java 换取 principal、60 秒缓存、contextvar |
| `agent-svc/app/mcp/auth.py` | 纯 ASGI 中间件，统一返回 401 JSON |
| `agent-svc/app/mcp/query.py` | 结构化查询构建：视图/列白名单、敏感列拒绝、操作符白名单、limit 钳制 |
| `agent-svc/app/mcp/tools.py` | 4 个工具实现 + run/audit 包装 + `TOOL_RISK` |
| `agent-svc/app/mcp/resources.py` | 5 个资源实现 |
| `agent-svc/app/mcp/server.py` | FastMCP 装配、注册、`build_asgi()`、`mcp_lifespan` |

### 4.2 新建（Python 测试）

| 文件 | 覆盖 |
| --- | --- |
| `agent-svc/tests/test_mcp_principal.py` | 空 Key、无效 Key、缓存命中、Java 不可达 fail-closed |
| `agent-svc/tests/test_mcp_query.py` | 未知视图/列、敏感列、非法操作符、limit 钳制、默认列展开 |
| `agent-svc/tests/test_mcp_tools.py` | READ 复用 scope、DRAFT 只打 actions 接口、审计 mode='mcp' |
| `agent-svc/tests/test_mcp_resources.py` | 字典不含敏感列、契约与 `TOOL_RISK` 一致 |

### 4.3 修改（Python）

| 文件 | 改动 |
| --- | --- |
| `agent-svc/app/config.py` | 新增 `principal_cache_seconds` |
| `agent-svc/app/semantic/catalog.py` | 新增 `cached_catalog(dsn)` |
| `agent-svc/app/main.py` | 挂载 `/mcp`，接 `mcp_lifespan` |
| `agent-svc/pyproject.toml` | 依赖加 `mcp>=1.9,<2` |
| `agent-svc/Dockerfile` | pip 安装清单同步 |

### 4.4 新建（SQL）

| 文件 | 职责 |
| --- | --- |
| `deploy/initdb/16_api_key.sql` | 建 `erp.sys_api_key`，预置两把演示 Key 的 SHA-256 |

### 4.5 新建（Java）

| 文件 | 职责 |
| --- | --- |
| `erp/erp-agent-gateway/.../audit/AgentActionController.java` | `POST /internal/agent/actions` |
| `erp/erp-admin/.../security/ApiKeyMapper.java` | 按摘要查 Key、更新 `last_used_at` |
| `erp/erp-admin/.../security/McpPrincipalController.java` | `POST /internal/agent/mcp-principal` |
| `erp/erp-admin/src/test/.../McpPrincipalControllerTest.java` | 令牌校验、Key 无效、principal 返回 |
| `erp/erp-agent-gateway/src/test/.../AgentActionControllerTest.java` | 令牌校验、落库调用 |

### 4.6 修改（Java）

| 文件 | 改动 |
| --- | --- |
| `AgentAuditRepository.java` | 新增 `insertAction(...)`、`findRuns(...)` |
| `JdbcAgentAuditRepository.java` | 实现上述两个方法 |
| `AgentAuditService.java` | 新增 `findRuns` 委托 |
| `AgentAuditController.java` | 新增 `GET /internal/agent/runs` |

### 4.7 部署

| 文件 | 改动 |
| --- | --- |
| `deploy/docker-compose.yml` | 无需新增环境变量（Key 在库内） |

---

## 5. 关键实现约束

1. **所有 READ 工具必须走同一条链路**：`build_semantic_query → validate_sql → apply_scope → execute`。不允许直接拼字符串执行。
2. **`apply_scope` 的入参必须是完整 catalog 构建的 `scope_columns`**，不是只含被查视图的字典——否则视图未登记会漏判。
3. **MCP 工具函数保持同步 `def`**：FastMCP 在线程池执行，`psycopg` / `httpx` 同步客户端可直接用。
4. **审计失败不影响 READ 结果**（除 DRAFT）：READ 的审计异常只记日志；DRAFT 的 `start_run` 失败必须中止，因为 `agent_action.run_id` 有外键。
5. **401 由中间件统一返回 JSON**，不得把异常透传成 500。
6. **`erp://audit/runs` 只能查当前 Key 对应用户**，不接受调用方传 userId。
7. **Key 明文只出现在 seed SQL 与文档**，代码与日志不得打印完整 Key。

---

## 6. 验收标准

### 6.1 自动化

| 命令 | 期望 |
| --- | --- |
| `cd agent-svc && python -m pytest -q` | 原 47 条 + 新增 4+9+4+4 = 68 全绿 |
| `cd erp && mvn -q clean test` | 原 21 条 + 新增 4 条全绿 |

### 6.2 协议冒烟（必须真实执行）

```powershell
curl.exe -s -X POST http://127.0.0.1:8000/mcp `
  -H "Authorization: Bearer erp_demo_buyer_key_0001" `
  -H "Content-Type: application/json" `
  -H "Accept: application/json, text/event-stream" `
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"smoke","version":"0"}}}'
```

期望：`serverInfo.name = erp-mcp`。

再验 `tools/list`、`resources/list`、`tools/call`（`query_semantic` 查 `v_inventory_batch`）。

### 6.3 安全验证

| 用例 | 期望 |
| --- | --- |
| 无 Key 调 `/mcp` | 401 |
| 错误 Key | 401 |
| `status='1'` 的 Key | 401 |
| `query_semantic(view="v_purchase_order", columns=["total_amount"])` | 报错「敏感列不允许访问」 |
| `query_semantic(view="erp.po_order")` | 报错「未知视图」 |
| buyer Key 查 `v_supplier_perf`（无行级谓词列） | 报错「需要全量数据权限」 |
| buyer Key 查 `v_inventory_batch` | SQL 中含 `dept_id IN (1, 2)` |
| `create_receipt_draft` | `erp.agent_action` 新增 `status='pending'`，`erp.grn_receipt` 行数不变 |

### 6.4 审计验证

```sql
SELECT mode, count(*) FROM erp.agent_run GROUP BY mode;
SELECT tool_name, risk_level, ok FROM erp.agent_tool_call ORDER BY id DESC LIMIT 10;
```

期望：出现 `mcp` 行；`create_receipt_draft` 的 `risk_level` 为 `DRAFT`。

---

## 7. 风险与对策

| 风险 | 对策 |
| --- | --- |
| `mcp` SDK 版本差异导致挂载路径/生命周期不兼容 | 锁定 `>=1.9,<2`；用 6.2 冒烟验证；失败则退回独立 uvicorn 进程并改 compose 端口 |
| Key 明文泄露 | 库里只有摘要；文档中的演示 Key 上线前吊销；日志只记 `key_hash` 前 8 位 |
| 每次请求打一次 Java 造成放大 | 60 秒按 `sha256(key)` 缓存 |
| MCP 成为越权入口 | 统一走 `apply_scope`；敏感列拒绝；不接受调用方传 userId |
| 审计写失败拖垮查询 | READ 只记日志；DRAFT 前置强校验 |

---

## 8. 已确认决策

| 决策 | 结论 |
| --- | --- |
| MCP Server 部署形态 | `agent-svc` 内挂载 `/mcp`，不新建容器 |
| 认证方式 | MCP 专用 API Key，Java 侧校验并解析 principal |
| 交付范围 | 4 tools + 5 resources |
