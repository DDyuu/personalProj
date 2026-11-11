# Tasks

> 详细代码、测试清单与验收口径见 `docs/superpowers/plans/2026-11-11-m4-entry.md`。本列表只做进度跟踪。

- [x] Task 1: 数据库授权与动作索引
  - [x] 新增 `deploy/initdb/18_doc_entry.sql`（`erp_agent_ro` 读 `md_material` / `md_warehouse`、`idx_agent_action_status`）
  - [x] 新卷重跑与已有库 `psql` 补跑两种路径都验证通过

- [x] Task 2: Java HITL 仓储、服务与接口
  - [x] `DocEntryRepository` / `JdbcDocEntryRepository`（动作锁、PO 行锁、GRN 插入）
  - [x] `DocEntryService`（确认事务重新校验、驳回、兼容扁平 payload）
  - [x] `DocEntryController`（`/api/agent/entry/actions**`）
  - [x] 补 `GET /internal/agent/actions/{id}`
  - [x] `DocEntryServiceTest` 覆盖正常/超收/已处理/批次生成/驳回

- [x] Task 3: BFF 抽取转发
  - [x] `EntryExtractClient` 转发 `/entry/extract`（Internal Token）
  - [x] `EntryExtractController` 从 JWT 解析 `user_id/data_scope/dept_ids`
  - [x] 控制器测试覆盖参数校验与错误映射

- [x] Task 4: Python 抽取基础
  - [x] `app/skills/doc_extraction/SKILL.md`
  - [x] `app/entry/schema.py`（模型 + JSON 解析 + `ExtractionError`）
  - [x] `app/entry/ocr.py`（文本 / PDF 文本层 / 可选 OCR）
  - [x] `app/entry/prompt.py`、`app/entry/extract.py`（重试一次）

- [x] Task 5: Python 匹配与校验
  - [x] `app/entry/lookup.py`（PO / 仓库 / PO 行内 pg_trgm 匹配）
  - [x] `app/entry/validate.py`（分级、批次生成、日期归一）

- [x] Task 6: Python 编排与路由
  - [x] `app/entry/erp_client.py`、`app/entry/service.py`（审计 + 写 pending 动作）
  - [x] `app/api/entry.py`、`app/main.py` 注册
  - [x] 兼容 M2 扁平 payload（配合 Task 2）

- [x] Task 7: MCP 工具与资源
  - [x] `extract_receipt_document`（DRAFT）
  - [x] `erp://draft/receipt/{action_id}` 与契约清单
  - [x] `tests/test_mcp_entry.py`

- [x] Task 8: 桌面端单据录入
  - [x] `api.js` 新增 entry 请求
  - [x] `App.vue` 统一头部 + 视图切换
  - [x] `ChatView.vue` 移除重复头部
  - [x] `EntryView.vue` 上传/草稿表/确认/驳回/过账

- [x] Task 9: 评测、样本与演示
  - [x] `eval/entry_cases.jsonl`（8 场景）+ `eval/run_entry_eval.py`
  - [x] `tests/test_entry_eval.py`
  - [x] `deploy/samples/*`、`deploy/demo_m4.py`
  - [x] 全量回归（mvn / pytest / 两个 eval / demo）

- [x] Task 10: 修复过账 204 空响应导致前端误判失败
  - [x] `desktop/src/api.js` 的 `requestJson` 在 `status === 204` 时返回 `null`
  - [x] `npm run build:renderer` 通过，`EntryView` 过账后能正确置为已过账

# Task Dependencies
- Task 2、3 依赖 Task 1 的授权
- Task 5 依赖 Task 4 的 schema
- Task 6 依赖 Task 4、5
- Task 7 依赖 Task 6
- Task 8 依赖 Task 3、6
- Task 9 依赖 Task 1-8
