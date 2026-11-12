# 单据录入 HITL 对话实现计划

## Context

现有单据录入是"一次性表单"：上传 → 严格抽取（缺 `po_no`/`lines` 直接 422）→ 生成草稿 → 人工在表单里确认。用户希望把这段变成 **HITL 对话**：系统识别出部分信息后，逐项追问缺失/歧义字段，补全后生成待确认草稿，再由人确认写入。

目标：新增独立的"对话录入"页签，保留现有表单式录入不变；对话只使用确定性状态机，LLM 仍只负责文档抽取，所有业务校验、权限、动作创建复用现有代码。

## 交互与状态机

**会话由客户端携带**，服务端无会话表，每轮重新查 PO、重建草稿、重新校验，不信任客户端推导字段。

```
stage: collect | created | blocked
session = {
  sessionId, idempotencyKey,
  poNo, receiptDate, warehouseCode,
  lines: [{lineNo, materialName, qty, materialCode, unitPrice, batchNo}],
  answers: {questionId: value},
  actionId, extractMode
}
response = {
  stage, message, session,
  questions: [{id, kind, prompt, options?, max?, issueCode?}],
  draft: {...} | null,
  actionId: int | null,
  runId
}
```

问题 id 固定，便于服务端校验答案归属：

- `header.po_no`：文本
- `header.receipt_date`：日期（可"使用今天"）
- `header.warehouse`：下拉（`lookup.warehouses()`）
- `lines.new`：textarea，格式 `物料名称,数量[,单价][,批次号]`
- `line.{n}.material`：文本
- `line.{n}.qty`：数字（超量时带 `max=remaining`）
- `line.{n}.candidate`：下拉，选项来自 `DraftLine.candidates`，**值为 `materialCode`**

**推进顺序**：

1. 缺 `poNo` → 文本题；PO 不存在/未审批/越权 → 重问单号并提示原因。
2. `lines` 为空 → `lines.new`。
3. 行缺 `materialName`/`qty` → 逐行补全。
4. 缺/非法收货日期 → 日期题；缺/未知仓库 → 仓库下拉（这两项虽然 `build_draft` 会默认，但对话里必须显式确认）。
5. 调用 `build_draft` 后：
   - `line.candidates` 非空且问题为 `match_ambiguous` / `material_unmatched` → 候选下拉；
   - `qty_over` / `qty_invalid` → 数字题，超量时给 `max`；
   - `material_unmatched` 且无候选 → 文本题。
6. 仍有 blocker 但没有可生成的问题 → `blocked`，提示重新上传或走表单录入。
7. `blockers == 0` 且 `lines` 非空 → 创建 pending action，返回 `created` + `draft` + `actionId`。只有 warning（价格偏差等）不阻断。

**答案回填规则**：

- 候选答案只写入 `materialCode`，下一轮重新走 `build_draft` 的精确匹配，绝不把客户端 `poLineId` 直接写进 payload。
- 只接受上一轮 `questions` 里出现过的 id；未知 id → 400。
- 每轮限制：lines ≤ 50、字符串 ≤ 200、answers ≤ 20、base64 ≤ 12MB。

## 实现步骤

### 1. 宽松抽取

- `agent-svc/app/entry/schema.py`：新增 `PartialLine`、`PartialExtraction` 与 `parse_extraction_partial()`。JSON 非法才抛错；缺 `po_no`/`lines`/`qty` 只记录 `errors`，不中断。
- `agent-svc/app/entry/extract.py`：新增 `extract_document_partial()`，单次调用；JSON 无法解析时返回空 `PartialExtraction(errors=["parse_failed"])`，让对话转为手填。
- 严格版 `parse_extraction` / `extract_document` 保持不动，现有 `/entry/extract` 行为不变。

### 2. 对话状态机

新增 `agent-svc/app/entry/chat.py`：

- `ChatSession.from_dict/to_dict`：字段白名单、类型归一、边界校验；`idempotencyKey` 在 start 时生成 UUID。
- `EntryChatService.start(command)`：OCR/文本 → 宽松抽取 → 组装 session → `advance()`。
- `EntryChatService.answer(session, answers, command)`：应用答案 → `advance()`。
- `_advance()`：按上面的顺序生成问题或创建 action；`draft` 在缺 PO/行时允许为 `null`。
- 创建 action 时 payload 为 `{"draft": draft.as_dict(), "idempotencyKey": session.idempotencyKey}`；已有 `actionId` 时通过 `erp.get_action()` 回读，不重复创建。
- 每轮独立审计：`start_run` → `extract_document`（首轮）/ `create_receipt_draft`（创建轮）→ `finish_run(success/failed)`，沿用现有 `AuditClient`。

### 3. Python HTTP 入口

`agent-svc/app/api/entry.py` 增加 `POST /entry/chat`：

- 请求：`action=start|answer`、`user_id`、`data_scope`、`dept_ids`、文件字段或 `session`/`answers`。
- 校验内部 token、user_id、action 与必填字段；`data_scope in ("1","all")` 时 `dept_ids=None`。
- 异常映射：`ChatSessionError/ValueError` → 400；`ExtractionError/UnsupportedDocument/DraftError` → 422；`httpx.HTTPError` → 502。
- `app/main.py` 已注册 entry router，无需新增挂载。

### 4. Java BFF 与幂等

- `EntryExtractClient` 增加 `chat(Map)`，复用 `SimpleClientHttpRequestFactory` 转发 `/entry/chat`。
- 新增 `EntryChatController` `/api/agent/entry/chat`：JWT 取 userId，`DataScopeResolver` 取权限，**强制覆盖** `user_id/data_scope/dept_ids`；校验 start 必须有文件、answer 必须有 session；下游 4xx/5xx 保留状态。
- 幂等：`AgentAuditRepository` 增加 `findPendingActionByIdempotencyKey(key)`；`JdbcAgentAuditRepository` 用 `payload->>'idempotencyKey'` 查 pending 的 `create_receipt_draft`；`AgentActionController.create` 命中则直接返回已有 id。
- 更新 `AgentAuditServiceTest.CapturingRepository` 实现新方法。

### 5. 桌面端

- `desktop/src/api.js`：新增 `entryChat(token, body)`。
- 新增 `desktop/src/views/EntryChatView.vue`：
  - 顶部"重新开始"；消息列表（assistant/user）；
  - 上传/粘贴作为首轮输入；问题按 `kind` 渲染 text/date/select/number/textarea；
  - 候选下拉显示 `物料编码 · 名称 · 剩余量`；
  - `created` 后展示只读草稿表 + 确认/驳回，复用 `approveEntryAction/rejectEntryAction/postGrn`；
  - 消息、session、draft 写入 `sessionStorage`（按 userId），刷新/切页不丢。
- `desktop/src/App.vue` 新增"对话录入"tab，保留原"单据录入"。

### 6. 测试

Python：

- `tests/test_entry_schema_partial.py`：完整/缺 PO/空行/非法 JSON。
- `tests/test_entry_chat_service.py`：
  - 缺 PO 只出文本题且不创建 action；
  - 回答 PO 后出日期/仓库题；
  - 候选选择写回 materialCode 并最终创建；
  - `qty_over` 回答合法数量后 blockers 归零；
  - 空 lines、仍有 blocker 时不创建；
  - 同一 session 重复提交只创建一次；
  - 审计首轮 `extract_document`、创建轮 `create_receipt_draft`。
- `tests/test_entry_chat_api.py`：token、action 校验、session 边界、422/400。

Java：

- `EntryChatControllerTest`：未认证 401；start/answer 转发且覆盖 principal；缺文件/缺 session 400；下游错误透传。
- `AgentActionControllerTest`：相同 idempotencyKey 返回已有 id、不再 insert。

## 涉及文件

**新增（Python）**
- `agent-svc/app/entry/chat.py`
- `agent-svc/tests/test_entry_schema_partial.py`
- `agent-svc/tests/test_entry_chat_service.py`
- `agent-svc/tests/test_entry_chat_api.py`

**修改（Python）**
- `agent-svc/app/entry/schema.py`
- `agent-svc/app/entry/extract.py`
- `agent-svc/app/api/entry.py`

**新增（Java）**
- `erp/erp-admin/src/main/java/com/erp/admin/agent/EntryChatController.java`
- `erp/erp-admin/src/test/java/com/erp/admin/agent/EntryChatControllerTest.java`

**修改（Java）**
- `erp/erp-admin/src/main/java/com/erp/admin/agent/EntryExtractClient.java`
- `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditRepository.java`
- `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/JdbcAgentAuditRepository.java`
- `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentActionController.java`
- 相关测试 Repository/Controller

**新增/修改（桌面端）**
- `desktop/src/views/EntryChatView.vue`（新增）
- `desktop/src/api.js`
- `desktop/src/App.vue`

## 验证

```powershell
# Python
cd c:\Users\sunji\Desktop\personalProj\agent-svc
python -m pytest tests/test_entry_schema_partial.py tests/test_entry_chat_service.py tests/test_entry_chat_api.py -q
python -m pytest -q

# Java
cd c:\Users\sunji\Desktop\personalProj\erp
mvn -q -pl erp-admin,erp-agent-gateway -am "-Dtest=EntryChatControllerTest,AgentActionControllerTest" "-DfailIfNoTests=false" "-Dsurefire.failIfNoSpecifiedTests=false" test

# 前端
cd c:\Users\sunji\Desktop\personalProj
npm --prefix desktop run build:renderer
```

真实 E2E（服务已启动）：

1. 登录后进入"对话录入"，粘贴一份缺采购单号的送货单文本 → 应出现单号输入题；
2. 输入一张 APPROVED 且未收齐的 PO → 应继续问仓库/日期；
3. 若物料有歧义，选择候选 → 最终返回 `created` + 草稿 + `actionId`；
4. 点击确认 → 生成 `GRN-*` 草稿；再点过账 → 库存写入；
5. 查 `erp.agent_action` 确认只有一条 pending/approved 记录，`erp.agent_run` 每轮状态已收尾。

验收标准：

- 缺字段不会直接 422，而是变成可回答问题；
- 空 lines 或有未解决 blocker 时绝不创建 action；
- 候选选择只回填 `materialCode`，越权 `poLineId` 无法写入；
- 重复提交同一 session 不产生第二条 action；
- 原 `/api/agent/entry/extract` 表单链路完全不受影响。

## 风险与取舍

- **幂等**：客户端 session 可被伪造，真正兜底在 Java 按 `idempotencyKey` 查 pending；仍建议前端提交时禁用按钮。
- **宽松解析**：模型可能返回半截 JSON，`parse_errors` 会在消息里提示，必要时转到手填。
- **多行同 PO 行超收**：现有校验按单行比较剩余量，对话层暂不做汇总校验；这是既有行为，不在本次扩大。
- **UI 状态**：用 sessionStorage 保存，换浏览器/清缓存会丢会话，需要重新上传。
- **日期/仓库缺失**：`build_draft` 会默认今天/第一个仓库，对话层在调用前显式拦截并追问，避免静默选错。
