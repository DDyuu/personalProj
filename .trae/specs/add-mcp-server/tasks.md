# Tasks

> 完整代码见 `docs/superpowers/plans/2026-11-11-m2-mcp-server.md`，本文件为可验收的任务分解。

- [x] Task 1: API Key 表与 Java 换取接口
  - [x] SubTask 1.1: 新建 `deploy/initdb/16_api_key.sql`，建 `erp.sys_api_key`，用 `digest()` 预置 `erp_demo_admin_key_0001` / `erp_demo_buyer_key_0001` 的 SHA-256，`ON CONFLICT (key_hash) DO NOTHING`
  - [x] SubTask 1.2: 新建 `erp/erp-admin/src/main/java/com/erp/admin/security/ApiKeyMapper.java`（`findActiveByHash`、`touch`）
  - [x] SubTask 1.3: 新建 `erp/erp-admin/src/main/java/com/erp/admin/security/McpPrincipalController.java`（`POST /internal/agent/mcp-principal`，校验内部令牌 → 摘要查 Key → `DataScopeResolver` 解析 → 返回 principal）
  - [x] SubTask 1.4: 新建 `McpPrincipalControllerTest.java`，覆盖内部令牌错误 403、Key 无效 401、正常返回 principal
  - [x] SubTask 1.5: `cd erp && mvn -q clean test`，期望 `BUILD SUCCESS`

- [x] Task 2: Java 审计只读接口与 DRAFT 动作接口
  - [x] SubTask 2.1: `AgentAuditRepository` 增加 `insertAction(UUID, String, String)`、`findRuns(Long, int)`
  - [x] SubTask 2.2: `JdbcAgentAuditRepository` 实现两方法（`INSERT ... RETURNING id`、按 `user_id` 倒序 `LIMIT`）
  - [x] SubTask 2.3: `AgentAuditService` 透出 `findRuns`
  - [x] SubTask 2.4: `AgentAuditController` 增加 `GET /internal/agent/runs`
  - [x] SubTask 2.5: 新建 `AgentActionController.java`（`POST /internal/agent/actions`，只写 pending）
  - [x] SubTask 2.6: 新建 `AgentActionControllerTest.java`，覆盖 403 与正常落库
  - [x] SubTask 2.7: `cd erp && mvn -q clean test`，期望累计新增 5 条通过

- [x] Task 3: Python 依赖与配置
  - [x] SubTask 3.1: `pyproject.toml` 依赖加 `mcp>=1.9,<2`
  - [x] SubTask 3.2: `agent-svc/Dockerfile` 的 pip 清单同步
  - [x] SubTask 3.3: `app/config.py` 加 `principal_cache_seconds: int = 60`
  - [x] SubTask 3.4: `app/semantic/catalog.py` 加 `cached_catalog(dsn)` 进程内缓存
  - [x] SubTask 3.5: `cd agent-svc && pip install -e ".[dev]" && python -m pytest -q`，期望原 47 passed

- [x] Task 4: API Key 身份解析与 Bearer 中间件
  - [x] SubTask 4.1: 新建 `tests/test_mcp_principal.py`（空 Key、无效 Key、缓存命中、Java 500 fail-closed、header 提取），先跑出 `ModuleNotFoundError`
  - [x] SubTask 4.2: 新建 `agent-svc/app/mcp/__init__.py`、`principal.py`（`Principal`、`AuthError`、`extract_key`、`fingerprint`、`resolve_principal`、contextvar）
  - [x] SubTask 4.3: 新建 `agent-svc/app/mcp/auth.py`（纯 ASGI 中间件，401 返回 JSON，不进入协议层）
  - [x] SubTask 4.4: `python -m pytest tests/test_mcp_principal.py -q`，期望 5 passed

- [x] Task 5: 结构化语义查询构建器
  - [x] SubTask 5.1: 新建 `tests/test_mcp_query.py`（默认非敏感列、敏感列/敏感过滤/敏感排序拒绝、未知视图/列、非法操作符、limit 钳制、`in` 引号化）
  - [x] SubTask 5.2: 新建 `agent-svc/app/mcp/query.py`（`OPERATORS` 白名单、`_table` / `_column` / `_condition`、`build_semantic_query`）
  - [x] SubTask 5.3: `python -m pytest tests/test_mcp_query.py -q`，期望 9 passed

- [x] Task 6: 四个工具与审计包装
  - [x] SubTask 6.1: 新建 `tests/test_mcp_tools.py`（scope 注入、all 不加谓词、DRAFT 只打 actions、无 WRITE 工具）
  - [x] SubTask 6.2: 新建 `agent-svc/app/mcp/tools.py`（`TOOL_RISK`、`_record` / `_safe_tool_call`、`_read`、4 个工具函数，READ 审计失败仅告警、DRAFT 严格）
  - [x] SubTask 6.3: `python -m pytest tests/test_mcp_tools.py -q`，期望 4 passed

- [x] Task 7: 四个静态资源 + 一个资源模板
  - [x] SubTask 7.1: 新建 `tests/test_mcp_resources.py`（字典不含敏感列、指标口径、归因占位 `available=false`、契约与 `TOOL_RISK` 一致）
  - [x] SubTask 7.2: 新建 `agent-svc/app/mcp/resources.py`（`RESOURCE_URIS` + 5 个函数）
  - [x] SubTask 7.3: `python -m pytest tests/test_mcp_resources.py -q`，期望 4 passed

- [x] Task 8: 装配 MCP Server 并挂载
  - [x] SubTask 8.1: 新建 `agent-svc/app/mcp/server.py`（`FastMCP("erp-mcp", stateless_http=True, streamable_http_path="/")`、注册 4 tools / 4 静态资源 + 1 资源模板、`build_asgi()`、`mcp_lifespan`）
  - [x] SubTask 8.2: 修改 `agent-svc/app/main.py` 挂载 `/mcp` 并接 lifespan
  - [x] SubTask 8.3: `python -m pytest -q`，实测 72 passed（47 + 5 + 9 + 4 + 5 + 2）
  - [x] SubTask 8.4: 启动 uvicorn，`/health` 返回 200，无 Key 调 `/mcp` 返回 401（`{"error":"缺少 API Key"}`）

- [x] Task 9: 端到端验收
  - [x] SubTask 9.1: 中间件以容器运行（`erp-postgres` / `erp-rabbitmq`）；应用层用本机进程（`erp-admin` jar + `agent-svc` uvicorn）完成验收，未执行镜像构建；已有卷时手动应用 `16_api_key.sql`
  - [x] SubTask 9.2: 查 `erp.sys_api_key`，两行 `status='0'`
  - [x] SubTask 9.3: `initialize` 返回 `serverInfo.name = erp-mcp`
  - [x] SubTask 9.4: `query_semantic(v_inventory_batch)` 返回 SQL 含 `dept_id IN (1, 2)`；admin 无该谓词
  - [x] SubTask 9.5: 请求 `columns=["amount"]` 被拒（「敏感列不允许访问：amount」）
  - [x] SubTask 9.6: `create_receipt_draft` 后 `grn_receipt` 保持 265 行、`agent_action` 新增 pending、`agent_run` 出现 `mcp`、`risk_level='DRAFT'`
  - [x] SubTask 9.7: 吊销 buyer Key 后 60 秒外调用返回 401，验证后已改回 `status='0'`
  - [x] SubTask 9.8: 修复 `GET /internal/agent/runs` 因 `@RequestParam` 缺显式名称导致的 500；复测 200 且 `erp://audit/runs` 只返回当前用户（user_id=2）

# Task Dependencies

- Task 2 依赖 Task 1（`AgentActionController` 写入的 `run_id` 由 Task 1 的 Key 身份产生，测试共用内部令牌配置）
- Task 6 依赖 Task 3（`cached_catalog`）与 Task 4（`current_principal`）与 Task 5（`build_semantic_query`）
- Task 7 依赖 Task 6（`TOOL_RISK`）与 Task 3（`cached_catalog`）
- Task 8 依赖 Task 4-7
- Task 9 依赖 Task 1、2、8 全部完成
- Task 3 与 Task 1 可并行（Java / Python 互不影响）
