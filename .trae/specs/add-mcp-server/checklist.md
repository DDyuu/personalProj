# Checklist

## 1. 数据与凭证

- [x] `deploy/initdb/16_api_key.sql` 建出 `erp.sys_api_key`，字段含 `user_id / name / key_hash(char64) / status / created_at / last_used_at`
- [x] 种子数据在库内只存 SHA-256 摘要（演示明文仅出现在 initdb 种子中用于生成摘要），运行时无明文回填逻辑
- [x] `UPDATE ... status='1'` 后该 Key 不再能换取 principal（实测 62 秒后返回 401，验证后已还原 `status='0'`）

## 2. Java 契约

- [x] `POST /internal/agent/mcp-principal` 在内部令牌错误时返回 403 且不查 Key 表
- [x] 有效 Key 返回 `userId / userName / deptIds / dataScope`，并刷新 `last_used_at`
- [x] 无效 Key 返回 401，不泄露「用户不存在」与「Key 不存在」的区别
- [x] `INSERT erp.agent_action ... status='pending'` 通过 `POST /internal/agent/actions` 生效（实测 action_id 递增、业务表不变）
- [x] `GET /internal/agent/runs` 只按传入 `userId` 查询，`limit` 被钳制在 100 以内（实测 200，全部 `user_id=2`）
- [x] `cd erp && mvn -q clean test` 全绿（26 tests，0 failures / 0 errors）

## 3. Python 身份与守卫

- [x] 无 Key / 错误 Key 调用 `/mcp` 返回 401 JSON，不是 500 也不是协议错误（实测 `{"error":"缺少 API Key"}`）
- [x] Java 返回 500 时 fail-closed（抛 `AuthError`），不放行
- [x] principal 按 `sha256(key)` 缓存，60 秒内不重复请求 Java
- [x] `columns` 省略时 SELECT 列表不含任何 `is_sensitive` 列
- [x] 敏感列出现在 `columns` / `filters` / `order_by` 时均被拒绝
- [x] 未知视图、未知列、非白名单操作符均被拒绝
- [x] `limit` 超过 `max_rows` 时被钳制

## 4. 工具与审计

- [x] `query_semantic` / `get_purchase_order` / `get_inventory_batches` 的 SQL 经 `validate_sql` 与 `apply_scope`
- [x] `apply_scope` 入参用完整目录构建，未登记视图被判为「需要全量数据权限」
- [x] `dataScope='all'` 时不注入部门谓词
- [x] `TOOL_RISK` 恰为 4 个工具，值只含 `READ` / `DRAFT`，无 `WRITE`
- [x] 每次 tool 调用产生 `agent_run(mode='mcp')` 与 `agent_tool_call`
- [x] READ 工具审计异常只告警；DRAFT 的 `start_run` 异常中止调用
- [x] 日志不打印完整 API Key（仅使用摘要做缓存键）

## 5. 资源

- [x] `erp://catalog/tables` 不含敏感列
- [x] `erp://catalog/metrics` 保留 `definition_note`
- [x] `erp://report/attribution/{id}` 返回 `available=false` 与原因
- [x] `erp://audit/runs` 只返回当前 Key 用户的流水
- [x] `erp://contract/tools` 的 tools 集合与 `TOOL_RISK` 完全一致

## 6. 验收

- [x] `cd agent-svc && python -m pytest -q` 72 passed
- [x] `initialize` 返回 `serverInfo.name = erp-mcp`
- [x] `tools/list` 4 个；`resources/list` 4 个静态资源 + `resources/templates/list` 1 个模板
- [x] buyer Key 查 `v_inventory_batch` 的返回 SQL 含 `dept_id IN (1, 2)`
- [x] `create_receipt_draft` 后 `erp.grn_receipt` 行数不变（保持 265）
- [x] `erp.agent_run` 出现 `mode='mcp'`，`create_receipt_draft` 的 `risk_level='DRAFT'`
- [x] 未执行任何 git 提交
