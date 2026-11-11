# Checklist

- [x] `app/track/state.py` 定义 `TrackState`，含 target/action/observations/tool_calls/status/timeline/blockers/next_actions
- [x] `app/track/tools.py` 复用 MCPTools 的只读查询，TrackTools 方法签名与 AttributionTools 对齐
- [x] `app/track/send_utils.py` 并行工具调用（单工具 15s 超时，失败不抛）
- [x] `app/track/graph.py` 显式 think/plan/act/synthesize 节点；plan 输出 tool_calls 列表支持并行；ambiguous 时结束
- [x] 最大步数限制（默认 10）到达后强制 synthesize，返回 partial 状态
- [x] `POST /track` 内部接口存在，审计 run + 每步 tool_call 记录，身份注入权限谓词
- [x] `POST /api/agent/track` BFF 入口从 JWT 解析 user_id/data_scope/dept_ids，下游异常映射 422/502
- [x] 追踪报告 JSON 含 target/status/timeline/blockers/next_actions/tool_call_history
- [x] 桌面端 App.vue 有 3 个 Tab（智能问数 / 单据录入 / 业务追踪），同一头部
- [x] TrackView.vue 展示逐节点 tool_call（含耗时）+ 时间线 + 阻断点 + 建议 + 状态
- [x] `eval/track_cases.jsonl` 6 场景 + `eval/run_track_eval.py` 离线可跑，退出码 0 要求 100% 完成率
- [x] `cd agent-svc && python -m pytest -q` 全绿（231 passed）
- [x] `cd erp && mvn -q test` 全绿（17 类 59 用例）
- [x] `python -m eval.run_attribution_eval` 仍 10/10
- [x] `python -m eval.run_entry_eval` 仍 8/8
- [x] 可选：MCP `track_business` 工具风险为 TRACE，注册成功
- [x] 全程未执行任何 git 命令
