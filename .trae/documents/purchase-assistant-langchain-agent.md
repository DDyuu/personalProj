# 采购助手（LangChain Agent）实现计划

## Context

当前 `agent-svc` 只有确定性流水线（NL2SQL）和手写节点驱动的 LangGraph 子图（归因、追踪），没有使用 LangChain Agent 的调度能力。用户希望真正用上 LangChain Agent，并允许必要的重构。

目标：新增一个**只读、多轮、可调工具**的"采购助手"，由 `langgraph.prebuilt.create_react_agent` 负责"选工具、定顺序、判断何时结束"，执行层继续复用项目自研的语义查询、列级校验、行级权限、审计与只读账号。现有 NL2SQL、归因、追踪链路行为不变。

## 关键设计决策

1. **Agent 框架**：使用 `create_react_agent`（LangGraph 1.2.20 已安装，是 LangChain 当前推荐的 ReAct Agent 实现）；不安装 `langchain` 主包。
2. **模型层**：新增 `OpenAICompatibleChatModel`，继承 `langchain-core` 的 `BaseChatModel`，内部仍调用现有 OpenAI 兼容网关。不安装 `langchain-openai`，规避 Python 3.14 上 `tiktoken` 无 wheel 的安装风险，也保持"一个模型网关"。
3. **执行层不自研第二套**：工具全部是薄包装，SQL 生成、敏感列拒绝、`apply_scope` 行级权限、只读连接、审计仍走现有模块。
4. **审计**：Java BFF 生成 `run_id` 并 `startRun(mode="interactive")`；Python 在同一 `run_id` 下按 `seq` 记录真实工具调用，不再补伪 `query_semantic` 记录。
5. **会话**：客户端保存消息历史，随请求带上（最近 6 轮、单条与总长限流）；v1 不新增会话表，不做流式输出。
6. **角色白名单**：`admin` 全量；`buyer` 采购/库存只读 + 制度检索；未知角色仅制度检索。未绑定的工具对模型不可见。

## 实现步骤

### 1. 配置与依赖

- `agent-svc/pyproject.toml`：显式增加 `langchain-core>=1.0,<2`；`langgraph>=1.0`（当前环境 1.2.20）。
- `agent-svc/app/config.py` 新增：
  - `assistant_max_steps = 6`
  - `assistant_total_timeout = 45`
  - `assistant_history_turns = 6`
  - `assistant_history_max_chars = 4000`

### 2. 抽取可复用的语义读取

- 新建 `agent-svc/app/semantic/read.py`：
  - `read_scoped(principal, view, filters, columns, order_by, limit)`：从 `app/mcp/tools.py::_read` 原样迁移，保留 `cached_catalog` + `build_semantic_query` + `validate_sql` + `apply_scope` + `execute`。
  - `read_fixed(principal, view, columns, filters, limit)`：用于 `v_receipt` 这类"视图存在但 `meta.column_catalog` 未登记列"的视图。列名来自硬编码白名单，值做 SQL 转义，`validate_sql` 后 `apply_scope`；不放开任意列。
- `app/mcp/tools.py::_read` 改为调用 `read_scoped`，MCP 行为与测试不变。

### 3. Assistant 执行上下文

新建 `agent-svc/app/assistant/context.py`：

- `AssistantContext` dataclass：`principal`、`run_id`、`audit`、`deadline`、`seq`（`itertools.count` + `Lock`）、`citations`、`tool_records`。
- `record(tool, args, ok, duration_ms, result)`：调用 `audit.tool_call(run_id, user_id, seq, ..., mode="interactive")`；失败只告警。
- 不依赖 `current_principal()`：Agent 在线程池中运行，ContextVar 不会自动跨线程。

### 4. 工具工厂

新建 `agent-svc/app/assistant/tools.py`：

- `build_tools(ctx, deps)`，用 `@tool` + 闭包捕获上下文，统一做 deadline 检查、异常转 `{"error": ...}`、结果截断（行数 ≤ 50、JSON ≤ 4000 字符）、审计记录。
- 工具与角色：
  - 通用：`query_semantic`、`get_purchase_order`、`get_grn`、`get_inventory_batches`、`get_stock_movement`、`match_material`、`search_policy`
  - 仅 `admin`：`get_ap_invoice`、`list_ap_accruals`、`search_cases`
  - 未知角色：仅 `search_policy`
- 数据来源：
  - `query_semantic` / `get_purchase_order` / `get_inventory_batches` / AP 工具 → `read_scoped`（只暴露目录已登记视图：`v_purchase_order`、`v_inventory_batch`、`v_inventory_turnover`、`v_material_slow_moving`、`v_ap_invoice`、`v_ap_accrual`）。
  - `get_grn` → `read_fixed` 查 `sem.v_receipt`（`grn_no/po_no/receipt_date/warehouse_name/status`）。
  - `get_stock_movement` → 复用 `app/track/tools.py::TrackTools.get_stock_movement`（物理表 `erp.st_movement`，不注入 dept 谓词），实例化时不传 audit，避免重复审计。
  - `match_material` → 复用 `TrackTools.match_material`（`pg_trgm`，主数据无部门归属）。
  - `search_policy` / `search_cases` → `app/kb/client.py::KbClient`。
- 引用收集：工具执行成功时，从结果里确定性提取 `doc_code/doc_title/section/content` 或 `po_no/grn_no`，写入 `ctx.citations`，不采用模型生成的引用。

### 5. 模型与 Agent

- 新建 `agent-svc/app/assistant/model.py`：
  - `OpenAICompatibleChatModel(BaseChatModel)`：`_generate` 调用 `/chat/completions`；`bind_tools` 用 `convert_to_openai_tool` 转 schema 并返回 `model_copy`；把响应 `tool_calls` 解析成 `AIMessage(tool_calls=[...])`；`content` 做字符串/块列表归一化。
  - `build_chat_model()`：未配置 `llm_base_url`/`llm_api_key` 时返回 `None`，HTTP 层返回 503，不复用 `FakeLLM`。
- 新建 `agent-svc/app/assistant/agent.py`：
  - `SYSTEM_PROMPT`：只读、禁止编造、必须引用制度条款、数据不足要说明、不输出 SQL、可用视图清单。
  - `run_assistant(question, history, principal, roles, run_id, model, deps)`：
    - 历史转为 `HumanMessage`/`AIMessage`，截断；
    - `create_react_agent(model, tools, prompt=SYSTEM_PROMPT, version="v2")`；
    - `ThreadPoolExecutor` + `future.result(timeout=assistant_total_timeout)`；`recursion_limit=2*max_steps+1`；
    - 返回 `{run_id, answer, citations, tool_calls, status, error}`；
    - 超时返回 `status="timeout"`（HTTP 504），其他异常 `status="error"`（HTTP 422）。

### 6. Python HTTP 入口

新建 `agent-svc/app/api/assistant.py`，并在 `app/main.py` 注册：

- `POST /assistant/chat`，校验 `X-ERP-Internal-Token`。
- 请求：`question`、`history`、`user_id`、`user_name`、`dept_ids`、`data_scope`、`roles`、`run_id`（可选）。
- 校验：question 非空且 ≤ 2000 字符；history ≤ 6 轮；`run_id` 为 UUID；`user_id > 0`。
- `run_id` 缺省时生成并 `startRun(mode="interactive")`，兼容直连调试。

### 7. Java BFF

- `erp-admin` 的 `UserMapper` 增加 `findRoleKeys(userId)`（`sys_role.role_key`，过滤 `status='0'`、`del_flag='0'`），不改 `LoginUser` record，避免扩散到 4 个现有测试。
- 新建 `AgentAssistantController`：
  - `POST /api/agent/assistant`
  - 从 `Authentication` 取 userId → `findById` → `DataScopeResolver.resolve` → `findRoleKeys`
  - 生成 runId → `auditService.startRun(runId, userId, "interactive")`
  - 组装 payload（含 runId、history、roles）→ 调用客户端
  - **不再补记**伪 `query_semantic` tool_call
- 新建 `AgentAssistantClient`（或扩展 `AgentChatClient` 增加 `assistantChat`）：
  - 复用 `SimpleClientHttpRequestFactory`（规避 uvicorn 丢 chunked body 的问题）
  - 显式设置 connect timeout 3s、read timeout 90s（现有客户端是无限等待）
- 异常映射：连接失败 502；下游 422/504 保留语义。

### 8. KbClient 小重构

`agent-svc/app/kb/client.py`：

- 构造参数增加可选 `user_id=0`、`mode="scheduled"`；
- `call(run_id, tool, args, seq=0)` 增加 `seq`；
- 默认值保持现有归因调用不变；助手侧传 `mode="interactive"`、真实 `user_id` 与递增 `seq`。

### 9. 桌面端

- `desktop/src/api.js`：新增 `assistantChat(token, question, history)`，走 `/api/agent/assistant`。
- 新建 `desktop/src/views/AssistantView.vue`：
  - 消息列表（user/assistant 气泡）、输入框、发送/加载态；
  - 每条助手消息可展开"工具调用轨迹"与"引用条款"；
  - 历史保存在组件内，刷新即清空（v1 约束）。
- `desktop/src/App.vue`：新增 tab「采购助手」，保留原「智能问数」。

### 10. 测试与评测

- `agent-svc/tests/test_assistant_tools.py`
  - 角色白名单：admin/buyer/未知角色得到的工具名集合；
  - 审计：`seq` 递增、`mode="interactive"`、失败仅告警；
  - `ScopeError`（空 dept_ids）转友好错误；
  - 结果截断与引用收集。
- `agent-svc/tests/test_assistant_agent.py`
  - `ScriptedChatModel(BaseChatModel)`：覆盖 `bind_tools` 返回自身，`_generate` 按脚本返回 `AIMessage`（含 `tool_calls`）；
  - 单工具 → 最终回答；多工具 → seq 递增；超时 → `status="timeout"`；历史截断。
- `agent-svc/tests/test_assistant_api.py`
  - 无内部 token → 403；空 question → 400；缺模型配置 → 503；正常路径返回 answer/citations/tool_calls。
- `erp-admin`：`AgentAssistantControllerTest`（@WebMvcTest）
  - 未认证 → 401；只 `startRun` 一次；roles 透传；下游异常 → 502/422。
- `agent-svc/eval/run_assistant_eval.py`
  - 离线 10 条脚本化用例：工具选择集合、引用命中、越权工具不可见、平均工具数；
  - 配置了真实模型时可选 `--live` 跑真实 Agent，输出同样指标。

## 涉及文件

**新增（Python）**
- `agent-svc/app/semantic/read.py`
- `agent-svc/app/assistant/{__init__,context,tools,model,agent}.py`
- `agent-svc/app/api/assistant.py`
- `agent-svc/tests/test_assistant_{tools,agent,api}.py`
- `agent-svc/eval/run_assistant_eval.py`

**修改（Python）**
- `agent-svc/pyproject.toml`
- `agent-svc/app/config.py`
- `agent-svc/app/main.py`
- `agent-svc/app/mcp/tools.py`
- `agent-svc/app/kb/client.py`

**新增（Java）**
- `erp/erp-admin/src/main/java/com/erp/admin/agent/AgentAssistantController.java`
- `erp/erp-admin/src/main/java/com/erp/admin/agent/AgentAssistantClient.java`
- `erp/erp-admin/src/test/java/com/erp/admin/agent/AgentAssistantControllerTest.java`

**修改（Java）**
- `erp/erp-admin/src/main/java/com/erp/admin/security/UserMapper.java`

**修改（桌面端）**
- `desktop/src/api.js`
- `desktop/src/App.vue`
- `desktop/src/views/AssistantView.vue`（新增）

## 验证

```powershell
# Python 单测
cd c:\Users\sunji\Desktop\personalProj\agent-svc
python -m pytest tests/test_assistant_tools.py tests/test_assistant_agent.py tests/test_assistant_api.py -q
python -m pytest -q

# 离线评测
python eval\run_assistant_eval.py

# Java 单测
cd c:\Users\sunji\Desktop\personalProj\erp
mvn -q -pl erp-admin -am -Dtest=AgentAssistantControllerTest test

# 桌面端构建
cd c:\Users\sunji\Desktop\personalProj
npm --prefix desktop run build:renderer

# 端到端（服务已启动）
$body = '{"run_id":"11111111-1111-1111-1111-111111111111","question":"PO-20241110-001 到哪了？要不要催供应商？","user_id":1,"user_name":"admin","dept_ids":null,"data_scope":"all","roles":["admin"],"history":[]}'
Invoke-RestMethod http://127.0.0.1:8000/assistant/chat -Method Post `
  -Headers @{"X-ERP-Internal-Token"="local-dev-token"} `
  -ContentType application/json -Body $body

# 审计核对：一次提问应只有真实工具调用，seq 从 1 递增
psql -U postgres -d erp -c "select run_id,seq,tool_name,risk_level,ok from erp.agent_tool_call order by id desc limit 20"
```

验收标准：

1. `buyer` 提问"某 PO 到货情况"时，Agent 至少调用 `get_purchase_order` / `get_grn` 之一，回答含数据来源；
2. `admin` 与 `buyer` 绑定的工具集合不同，未知角色只能检索制度；
3. 审计表中同一次对话只有一个 `run_id`，`seq` 连续，且没有伪 `query_semantic` 记录；
4. 空 `dept_ids` 的 `buyer` 查询部门视图时返回可读错误，不是 500；
5. 未配置模型时接口返回 503，不影响现有 `/chat`、`/track`。

## 风险与对策

- **create_react_agent 版本差异**：锁定 `langgraph>=1.0`，实现时用当前 1.2.20 验证 `prompt=`/`version="v2"` 参数。
- **超时线程无法强制终止**：工具入口检查 `deadline` 短路，返回已完成的 `tool_calls`；不承诺硬中断。
- **审计 FK**：Java 必须先 `startRun` 再转发；Python 直连调试时自行 `startRun`。
- **v_receipt 列目录未登记**：用 `read_fixed` + 硬编码安全列 + `apply_scope`，不放开任意列。
- **历史注入**：客户端 history 只接受 `user`/`assistant` 角色，服务端限长限条，忽略 `system`/`tool`。
