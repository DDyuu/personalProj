# Tasks

> 详细实现说明在 spec.md。本列表做进度跟踪；实现时可参考 M3 的归因子图模式（`app/attribution/graph.py`）。

- [x] Task 1: Python 追踪基础（状态 + 工具层 + 并行 Send 封装）
  - [x] `app/track/state.py`（`TrackState`：target/intent/action/observations/tool_calls/status/timeline/blockers/next_actions）
  - [x] `app/track/tools.py`（`TrackTools`：复用 `MCPTools` 的 `query_semantic / get_purchase_order / get_inventory_batches`，另加 `get_grn / get_stock_movement` 只读查询；方法签名与 `AttributionTools` 对齐）
  - [x] `app/track/send_utils.py`（`parallel_call(items, timeout_each=15)`：对工具列表并行调用，失败返回 error 不抛；用 `asyncio.gather` 或 ThreadPoolExecutor）
  - [x] `app/track/__init__.py`
  - [x] `tests/test_track_state.py`、`tests/test_track_tools.py`、`tests/test_track_send.py`

- [x] Task 2: 追踪 LangGraph 子图（think → plan → parallel_act → synthesize）
  - [x] `app/track/graph.py`：显式建 think/plan/act/synthesize 节点，不使用 `create_react_agent`
    - think：识别业务对象标识（PO-/GRN-/MAT- + 数字），歧义时返回 `ambiguous` 节点让用户选择
    - plan：输出 JSON `{"tool_calls": [{"tool": ..., "args": {...}}, ...], "reason": "..."}`，支持并行调用多个工具
    - act：逐工具执行（并行 Send），每调用追加到 `tool_call_history`，超时/异常写 error
    - synthesize：汇总 observations + timeline + blockers → `track_report` JSON，失败重试 1 次
    - 路由：`steps >= MAX_STEPS` 强制 synthesize；tool == `finish` 时 synthesize；ambiguous 结束
  - [x] `tests/test_track_graph.py`（FakeLLM 模拟 think/plan/act/synthesize 响应，无真实 DB/LLM）

- [x] Task 3: Python 编排服务 + 审计 + 超时控制
  - [x] `app/track/service.py`：`TrackService.run(principal, intent)` → 启动子图 → 返回报告
    - 审计：`AuditClient.start_run` + 每步 `tool_call`
    - 超时：子图总 30s，单工具 15s；超时返回 partial 报告
    - 身份：principal.user_id / principal.data_scope 注入 `query_semantic` 的权限谓词
  - [x] `app/api/track.py`：FastAPI 路由 `POST /track`（Internal Token），参数 `intent`、`target_ref`（可选）
  - [x] `app/main.py` 注册 `track.router`
  - [x] `tests/test_track_service.py`、`tests/test_track_api.py`

- [x] Task 4: Java BFF 追踪入口
  - [x] `erp/erp-admin/src/main/java/com/erp/admin/agent/TrackExtractClient.java`（RestClient 调 agent-svc `POST /track`，Internal Token）
  - [x] `erp/erp-admin/src/main/java/com/erp/admin/agent/TrackController.java`（`POST /api/agent/track`，从 JWT principal 解析 user_id/data_scope/dept_ids；下游异常映射 422/502）
  - [x] `erp/erp-admin/src/test/java/com/erp/admin/agent/TrackControllerTest.java`

- [x] Task 5: 桌面端追踪 Tab
  - [x] `desktop/src/api.js`：`trackIntent(token, intent, targetRef)`
  - [x] `desktop/src/App.vue`：Tab 改为 3 个（智能问数 / 单据录入 / 业务追踪），`TrackView v-else`（非 ChatView/EntryView 时显示）
  - [x] `desktop/src/views/TrackView.vue`：输入框 + 追踪过程（逐 tool_call 表格，标注耗时） + 报告面板（时间线 / 阻断点 / 建议 / 状态）
  - [x] `npm run build:renderer` 通过

- [x] Task 6: 评测集 + eval 脚本
  - [x] `eval/track_cases.jsonl`（6 场景：e01 PO 正常追踪、e02 PO 卡收货、e03 物料跨 PO 追踪、e04 歧义澄清、e05 最大步数强制收敛、e06 工具并行调用）
  - [x] `eval/run_track_eval.py`：`FixtureTrackTools` + `FakeLLM` 离线；输出工具调用数、并行调用识别率、报告完整性（timeline/blockers/next_actions 均非空），退出码 0 要求 100%
  - [x] `tests/test_track_eval.py`

- [x] Task 7: 回归与可选 MCP
  - [x] 回归：`python -m pytest -q` 全绿、`mvn -q test` 全绿、`run_attribution_eval` 10/10、`run_entry_eval` 8/8
  - [x] 可选：`app/mcp/tools.py` 新增 `track_business`（风险 TRACE），`app/mcp/server.py` 注册，`tests/test_mcp_track.py`

# Task Dependencies
- Task 2 依赖 Task 1
- Task 3 依赖 Task 2
- Task 4 与 Task 5 依赖 Task 3（或可并行，Java/桌面端只需要路由契约，不需要等 Python 实现）
- Task 6 依赖 Task 1-5
- Task 7 依赖 Task 1-6
