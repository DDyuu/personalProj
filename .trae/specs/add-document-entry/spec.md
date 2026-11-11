# 单据智能录入（M4）Spec

## Why
场景 1 只能回答问题，采购/仓库仍要手工把送货单敲成入库单。M4 用「文档 → 结构化草稿 → 人工确认 → 生成 GRN」把这一步做成可审计的半自动流程，体现「传统 ERP + AI 增强」的分层。

## What Changes
- 新增 `POST /api/agent/entry/extract`：桌面端上传/粘贴文档，经 Java BFF 转发到 agent-svc。
- agent-svc 新增确定性抽取流水线：文本 / 文本层 PDF / 可选图片 OCR → LLM JSON 抽取（重试一次）→ 物料映射 → 校验分级 → 写入 `pending` 待确认动作。
- 新增 HITL 确认/驳回接口：确认时 Java 在事务内重新校验并创建 `grn_receipt(DRAFT, created_by_agent=true)` 与 `grn_line`；过账仍走 M3 的 `POST /api/grn/{id}/post`。
- 新增 MCP 工具 `extract_receipt_document`（DRAFT）与资源 `erp://draft/receipt/{action_id}`。
- 桌面端新增「单据录入」视图：上传、草稿分级展示、修改、确认/驳回、过账。
- 新增 8 条离线评测用例与端到端演示脚本。
- 不新增中间件、不新增服务；不实现自动过账、云 OCR、学习型物料匹配。

## Impact
- Affected specs：场景 2 单据录入（设计文档 7.2 / 8.2 / 9.1 / 9.4 / 11.2 / 15.1 / 16.2）
- Affected code：
  - `deploy/initdb/18_doc_entry.sql`、`deploy/demo_m4.py`、`deploy/samples/*`
  - `erp/erp-agent-gateway`（HITL 仓储/服务）、`erp/erp-admin`（BFF 转发与控制器）
  - `agent-svc/app/entry/*`、`app/api/entry.py`、`app/mcp/{tools,resources,server}.py`、`eval/*`
  - `desktop/src/{api.js,App.vue,views/ChatView.vue,views/EntryView.vue}`

## ADDED Requirements

### Requirement: 文档抽取
系统 SHALL 接收文本 / 文本层 PDF / 可选图片，输出结构化收货草稿，并在抽取失败时返回可操作错误。

#### Scenario: 正常文本
- **WHEN** 用户提交包含采购单号、物料、数量的送货单文本
- **THEN** 返回 `actionId`、`draft.lines`、`extractMode`，且草稿 `blockers=0`

#### Scenario: 不支持的格式
- **WHEN** 提交图片但服务端未安装 OCR 依赖
- **THEN** 返回 422，文案提示改用文本粘贴或安装依赖

### Requirement: 确定性校验
系统 SHALL 只用 PO 行项目做物料匹配（编码精确优先，`pg_trgm` 阈值 0.25），并按规则表分级。

#### Scenario: 超过剩余量
- **WHEN** 某行数量大于 `po_line.qty - received_qty`
- **THEN** 该行 `level=block`，草稿 `blockers>=1`，界面禁止确认

#### Scenario: 单价偏差
- **WHEN** 单价与 PO 单价偏差 >5% 或 >10%
- **THEN** 分别标记 `warn`，仍允许人工确认

### Requirement: HITL 确认闸门
系统 SHALL 只允许 Java 写入业务表；确认动作必须在事务内重新校验动作状态、PO 状态、仓库与剩余量。

#### Scenario: 确认生成草稿单
- **WHEN** 用户确认一个 `pending` 动作
- **THEN** 创建 `grn_receipt(status='DRAFT', created_by_agent=true)` 与 `grn_line`，动作转 `approved` 并回写 `result.grnId/grnNo`

#### Scenario: 重复确认
- **WHEN** 同一动作再次确认
- **THEN** 返回 409，且不创建第二张 GRN

#### Scenario: 驳回
- **WHEN** 用户提交驳回理由
- **THEN** 动作转 `rejected`，之后不能再确认

### Requirement: 过账
系统 SHALL 复用 M3 的 `POST /api/grn/{id}/post` 完成库存写入，不新增过账路径。

#### Scenario: 过账入库
- **WHEN** 草稿 GRN 调用过账接口
- **THEN** 写入 `st_batch` / `st_movement` / `po_line.received_qty` 并变更单据状态

### Requirement: MCP 暴露
系统 SHALL 在 MCP 中以 DRAFT 风险登记抽取工具，并暴露草稿只读资源。

#### Scenario: 查看契约
- **WHEN** 读取 `erp://contract/tools`
- **THEN** 包含 `extract_receipt_document` 与 `erp://draft/receipt/{action_id}`

## MODIFIED Requirements

### Requirement: 待确认动作 payload
`erp.agent_action.payload` SHALL 同时兼容 M2 的扁平结构 `{poNo, lines}` 与 M4 的 `{draft: {...}, result: {...}, rejectReason}`；确认逻辑不得因 payload 形态不同而失败。

## REMOVED Requirements
无。
