# 架构设计详解

本文是 [README](../README.md) 的深度配套，解释「传统 ERP + AI 增强」平台的分层结构、数据权限链路、AI 安全边界、两个关键业务闭环、事件驱动与领域事件发布机制。总设计口径见 [docs/superpowers/specs/2026-11-10-erp-agent-platform-design.md](superpowers/specs/2026-11-10-erp-agent-platform-design.md)。

## 1. 分层架构

四个运行单元，互不嵌套：Electron 桌面客户端、Java 业务服务（`erp-admin`，端口 8080）、Python AI 服务（`agent-svc`，端口 8000）、两个中间件（PostgreSQL 16、RabbitMQ 3.13）。

### 1.1 桌面端（desktop/）

Electron + Vue 3 + Element Plus + Vite，是唯一客户端（不提供独立 Web 端）。界面分两层：

- **中间业务主体**：工作台、采购订单、收货管理、库存查询、应付发票五个视图，数据来自 `/api/biz/**`（查询）与既有 `/api/po/{id}/approve`、`/api/grn/{id}/post`（写操作）。
- **右侧 Agent 停靠栏**：常驻停靠，承载问数、采购助手、业务追踪三个场景；单据录入、对话录入、供应商风险以全屏弹层承载。停靠栏可折叠、可展宽，状态收敛在 `desktop/src/workbenchState.js`。

业务详情提供「问 Agent」入口：把单号预填到追踪页签，但不自动提交，是否发起由用户决定。Electron 主进程仍只负责窗口与 `erp:backend-url` IPC；渲染层直连 Java API。登录后 JWT 保存在渲染层会话中，页头常驻显示「昵称 · 数据权限范围」（`desktop/src/App.vue` 的 `scopeLabel` 计算属性），让权限边界对用户可见。

### 1.2 Java 应用层（erp/，Maven 多模块）

| 模块 | 职责 |
|---|---|
| `erp-common` | 领域事件模型（`DomainEvent`）等跨模块公共设施 |
| `erp-base` | 主数据：物料、供应商、客户、仓库 |
| `erp-trade` | 采购订单审批、收货单（GRN 草稿 → 过账、超收阻断） |
| `erp-stock` | 批次库存、库存流水、每日快照定时任务 |
| `erp-ap` | 应付：发票登记、三单匹配（`ApMatchPolicy`）、暂估生成与结算 |
| `erp-agent-gateway` | 「把业务能力翻译成 Agent 可安全使用的工具」的适配层：内部工具 API、领域事件发布（`RabbitEventPublisher`）、审计 |
| `erp-admin` | 聚合启动壳：Spring Security + JWT 认证、RBAC 与数据权限（`LoginUser` / `DataScopeResolver`）、`/api/biz/**` 业务查询与新建端点、Agent 相关 Controller（chat / entry / track / ap）、MCP Principal 下发 |

实现风格上的三个刻意选择：

- **JdbcTemplate 直查 + FOR UPDATE 行锁**：关键事务（GRN 过账、发票登记锁 PO 行）用显式行锁保证并发正确性，不依赖乐观锁重试。
- **写操作全部收敛在 Java 侧**：Agent 侧没有任何业务表写权限，写通道只有「待确认动作」一条路（见第 3 节）。
- **领域事件在事务提交后发布**（afterCommit，见第 6 节）：事件只报告「确实发生了」的事实。

### 1.3 PostgreSQL：多 schema 分层

| Schema | 内容 | 谁能访问 |
|---|---|---|
| `erp` | 全部业务表（`po_order`、`grn_receipt`、`st_batch`、`ap_invoice` 等） | 仅 `erp_admin`（Java 侧） |
| `sem` | 语义视图层，**Agent 只读的唯一入口**；视图统一输出 `dept_id` 供行级权限 | `erp_agent_ro`（只读） |
| `meta` | `table_catalog` / `column_catalog` 元数据，驱动 MCP 的列白名单与 `is_sensitive` 屏蔽 | `erp_meta_ro`（只读） |
| `kb` | 制度条款与归因案例（pgvector，512 维 bge-small-zh-v1.5），Agent 的工作记忆 | `erp_kb_rw`（读写），LLM 生成 SQL 的 guard 白名单不含 kb |

建库脚本在 `deploy/initdb/`，按文件名序号顺序执行：`00_extensions`（pgvector / pg_trgm）→ `01_schemas` → `10_base` / `11_trade` / `12_stock`（业务表）→ `13_meta` / `14_audit`（元数据与审计）→ `15_rbac` / `16_api_key`（账号与密钥）→ `17_agent_report` / `18_doc_entry` / `19_ap`（Agent 报告、待确认动作、应付）→ `20_views` / `21_view_grants`（sem 视图与授权）→ `22_catalog_seed`（语义目录种子）→ `30_kb`（知识库）。Docker 首次启动时由 `docker-entrypoint-initdb.d` 自动执行。

关键点：`21_view_grants.sql` 只把 `sem` 视图的 SELECT 权限授给 `erp_agent_ro`，业务表一个权限都不给——「Agent 看不到业务表」不是约定，是数据库授权层面的硬边界。

### 1.4 AI 服务（agent-svc/）

FastAPI + LangGraph + MCP，按包分层：

| 包 | 职责 |
|---|---|
| `app/api/` | HTTP 入口：`POST /chat`（问数）、`POST /entry/extract`（抽取）、`POST /track`（追踪）、`GET /health` |
| `app/semantic/` | 语义层：`catalog`（从 meta 加载目录）、`recall`（视图召回）、`guard`（sqlglot 校验 + 白名单）、`scope`（行级谓词注入）、`executor`（只读连接执行） |
| `app/mcp/` | MCP Server 三层：`tools.py`（工具实现 + TOOL_RISK 分级 + `_read`）、`resources.py`（资源）、`server.py`（FastMCP 装配，stateless Streamable HTTP 挂载于 `/mcp`，`PrincipalAuthMiddleware` 做 API Key 认证） |
| `app/entry/` | 单据抽取：`ocr`（PaddleOCR 本地推理）、`extract`（LLM 抽取）、`lookup`（主数据映射）、`validate`（规则校验）、`erp_client`（回写 Java 待确认动作） |
| `app/attribution/` | `rules.py`（SQL 规则引擎）+ `graph.py`（LangGraph 归因子图）+ `service.py`（报告落库） |
| `app/track/` | 多步业务追踪子图（`state` / `graph` / `tools`） |
| `app/events/` | RabbitMQ 消费者：`envelope.py`（信封校验）、`consumer.py`（bind / 幂等 / ack-requeue 语义） |
| `app/kb/` | 知识库：`store`（pgvector 检索）、`embedder`（ONNX，缺省降级关键词）、独立 kb MCP（挂载于 `/kb/mcp`） |
| `app/audit/` | MCP 运行审计上报 |

Java 侧调用 AI 服务走内网 HTTP + 内部令牌（`erp.internal-token`，默认 `local-dev-token`）；AI 服务回查 Java（如抽取结果回写待确认动作）使用同一内部令牌。

## 2. 数据权限链路

数据权限（全部 / 按部门）在整条链路上逐层收窄，任何一层都不能绕过前一层：

1. **登录**：`POST /api/auth/login` 返回 JWT。Java 侧 `DataScopeResolver` 把用户解析为 `LoginUser(userId, ..., deptIds, dataScope)`（`erp-admin/src/main/java/com/erp/admin/security/LoginUser.java`）。
2. **Java 业务查询**：所有涉及部门归属的查询都显式接收 `deptIds` 参数并过滤，例如 `ApInvoiceService.list(status, limit, deptIds)`、按 id 取详情前先 `assertVisible(head, deptIds)`；越权访问表现为「资源不存在」而不是 403，避免探测。
3. **MCP Principal 下发**：Java 的 `McpPrincipalController` 把当前用户的数据权限翻译成 MCP Principal（`data_scope` = `all` / `dept`，`dept_ids` 列表），AI 侧用 API Key 换取并缓存（`principal_cache_seconds`，默认 60 秒）。
4. **sem 视图**：`20_views.sql` 等脚本建的每个视图都带 `dept_id` 输出列（如 `v_purchase_order`、`v_receipt`），使行级过滤成为纯 SQL 谓词，不需要 Agent 理解业务归属。
5. **MCP 查询注入**：Agent 每次调用 `query_semantic` 工具，`tools.py` 的 `_read`（`app/mcp/tools.py:99`）从 Principal 取出 `data_scope` / `dept_ids`——`all` 则不注入，否则调用 `semantic/scope.py` 的 `apply_scope` 把 `dept_id IN (...)` 谓词注入 sqlglot 解析后的 SQL 再执行。模型侧无法伪造：谓词在服务端注入，且模型只能通过受限的 filters 参数表达过滤。

## 3. AI 安全边界设计

这是整个项目最重要的架构决策：**Agent 的能力边界由数据库授权 + 元数据白名单 + 工具分级三道硬约束划定，而不是靠提示词**。

### 3.1 账号分权（第一道边界）

- `erp_agent_ro`：只有 `sem` 视图 SELECT 权限（`21_view_grants.sql`），连 `kb` 都不在其 SQL 白名单内（`30_kb.sql` 明确注释）。
- `erp_meta_ro`：只有 `meta` 目录表读权限，用于加载语义目录。
- `erp_kb_rw`：只有 `kb` schema 读写权限，用于向量回填与案例归档——它写入的是「工作记忆」，不是业务数据。

### 3.2 meta 元数据白名单（第二道边界）

- `meta.table_catalog` / `meta.column_catalog` 是模型可见世界的**完整清单**：`agent-svc/app/semantic/catalog.py` 只从这两张表加载视图与列定义，`guard.py` 用 sqlglot 校验生成 SQL 只允许访问白名单内的对象；不在目录里的表/列对模型「不存在」。
- `column_catalog.is_sensitive = true` 的列（如金额类敏感字段）在两个位置被剔除：语义目录资源 `erp://catalog/tables` 暴露结构前（`mcp/resources.py`、`mcp/query.py`），以及工具返回列的裁剪——**敏感列对工具调用者不可见，而不仅是「提示模型别看」**。
- `synonyms` 同义词数组与 `definition_note` 口径说明也存放在目录里：用户说「呆滞库存」，目录把它映射为「长期未动批次」——取数准确率的主要杠杆是元数据工程，不是提示词调优。

### 3.3 TOOL_RISK 工具读写分级（第三道边界）

`app/mcp/tools.py` 顶部定义 `TOOL_RISK` 表，把 8 个 MCP 工具按风险分级：

- **只读工具**（`query_semantic`、`get_purchase_order`、`get_inventory_batches`、`get_ap_invoice`、`list_ap_accruals`）：直接走只读连接。
- **草稿类工具**（`create_receipt_draft`、`extract_receipt_document`）：只创建「待确认动作」，返回动作 id，不产生任何业务写入。
- **TRACE 类工具**（`track_business`）：启动只读的 LangGraph 追踪子图。

资源端（`erp://catalog/*`、`erp://report/attribution/{id}`、`erp://draft/receipt/{action_id}`、`erp://audit/runs` 等）同样全部只读。工具与资源的风险契约通过 `erp://contract/tools` 资源自描述，便于评审与测试断言。

### 3.4 写操作为什么不在 Agent 侧

四条理由，全部对应可验证的实现：

1. **权限硬边界**：Agent 数据库账号无 `erp` schema 写权限，「让模型直接写库」在物理上不可能。
2. **业务校验必须在事务内**：超收阻断、开票超量、价差阈值这些校验依赖 FOR UPDATE 行锁与多表一致性（见第 4、5 节），只有 Java 事务里做才可靠——把校验放模型侧等于没有校验。
3. **人在回路（HITL）**：AI 产物一律先成为「待确认动作」（`18_doc_entry.sql`），桌面端「单据录入」页签展示抽取结果，人工 approve 后才由 Java 进入真实业务事务（`POST /api/agent/entry/actions/{id}/approve`）；reject 则关闭动作。`created_by_agent` 标记贯穿业务表，前端对 AI 来源的单据做醒目提示。
4. **审计完整**：每次 MCP 调用经 `PrincipalAuthMiddleware` 记录运行审计（`erp://audit/runs` 可查），谁在什么时候用哪个工具看了什么，全部可追溯。

## 4. 业务闭环一：单据抽取 → 人工确认 → GRN 过账（M4）

```mermaid
flowchart TD
    A["送货单文件（文本 / PDF / 图片）"] --> B["agent-svc POST /api/entry/extract"]
    B --> C["OCR（PaddleOCR 本地）→ LLM 抽取结构化行<br/>→ 主数据映射（物料 / 仓库编码）→ 规则校验"]
    C --> D["待确认动作（erp.agent_action，状态 pending）"]
    D -->|"approve：人工确认"| E["创建 GRN 草稿（DRAFT）"]
    D -->|"reject"| X["关闭动作，不产生业务数据"]
    E --> F["Java 过账：FOR UPDATE 锁定 PO 行快照"]
    F -->|"本次收货累计超过订单未收数量"| G["阻断：拒绝过账并返回原因"]
    F -->|"校验通过"| H["库存批次入账 + 库存流水<br/>事务 afterCommit 发布 erp.grn.posted"]
```

要点：

- **抽取与确认分离**：LLM 只负责「看懂单据」（`app/entry/extract.py`），物料映射、数量价格合法性走确定性代码（`lookup.py` / `validate.py`）；确认动作由人触发，AI 产物永远不直接过账。
- **阻断项机制**：`GrnPostService` 在累加 `received_qty` 之前先取 PO 行快照（该文件第 52 行注释明确了这一顺序），用锁内快照判断超收——并发下两个过账请求不可能同时通过校验。`demo_m4.py` 用 `qty_scale=1000` 构造超收单据，验证返回阻断而不是静默入库。
- **事件衔接**：过账成功后 afterCommit 发布 `erp.grn.posted`，归因侧的 R1（交付风险）等规则据此感知收货进度。

## 5. 业务闭环二：发票登记 → 三单匹配 → 暂估闭环（M6）

三单 = 采购订单（PO）、收货单（GRN）、发票。匹配口径完全确定性，写死在 `erp-ap/src/main/java/com/erp/ap/invoice/ApMatchPolicy.java`（类注释明确「阈值写死在代码里，不交给模型判断」）：

- **数量口径**：本次开票数量 ≤ 已过账收货数量 − 累计已开票数量。
- **价格口径**：与 PO 单价偏差 > 5% 记 `PRICE_VARIANCE`（原因级别 WARN）；> 10% 标记 HIGH。
- **阻断口径**：物料未映射到 PO 行（`NO_PO_LINE`）、该行尚未收货（`NO_RECEIPT`）、开票超量（`QTY_OVER`）——任一行命中阻断类差异，整张发票进入 `EXCEPTION`。

```mermaid
stateDiagram-v2
    state "登记发票（锁 PO + 行级匹配）" as S0
    state "MATCHED" as S1
    state "PRICE_VARIANCE（价差 >5%）" as S2
    state "EXCEPTION（存在阻断类差异）" as S3
    state "人工放行审批" as S4
    state "暂估结算" as S5
    state "erp.invoice.received → 归因规则" as S6

    [*] --> S0
    S0 --> S1: 数量未超且价差 ≤5%
    S0 --> S2: 价差 >5%（>10% 为 HIGH）
    S0 --> S3: NO_PO_LINE / NO_RECEIPT / QTY_OVER
    S2 --> S4: 需审批
    S3 --> S4: 必须填写放行理由（note 为空则拒绝）
    S4 --> S6: 发票生效
    S1 --> S5: 结算该 PO 行当期暂估
    S2 --> S5
    S5 --> S6: afterCommit 发布事件
```

闭环的另一半是**暂估（accrual）**：

1. 按月生成暂估：对「已收货未开票」的采购行计提暂估（已收未开），可重复生成——已结算的行不会重复计提（幂等）。
2. 发票登记时，行匹配结果为 `MATCHED` 或 `PRICE_VARIANCE`（可开票）的行立即触发该 PO 行当期暂估的**结算**（`ApInvoiceService.settleAccruals`）。
3. 差异发票（`VARIANCE` / `EXCEPTION`）进入人工放行：`EXCEPTION` 必须附理由（note），否则审批被拒绝——放行留痕是财务合规要求。
4. 暂估列表 / 发票状态可在桌面端「应付匹配」页签查询，`demo_m6.py` 端到端演示上述 1→2→3→幂等重跑→查询。

同一事实也会驱动归因：`erp.invoice.received` 事件携带逐行 `matchStatus` / `amountDiff`，`app/attribution/rules.py` 对金额差异 ≥ 500 元的发票给出 `warn`（VARIANCE）/ `critical`（EXCEPTION）两档规则命中。

## 6. 事件驱动与领域事件发布

### 6.1 领域事件发布：事务 afterCommit

- `erp-common` 定义统一的 `DomainEvent`（eventType / source / aggregateId / payload），eventType 即 MQ routing key。
- `erp-agent-gateway` 的 `RabbitEventPublisher` 在事务活跃时注册 `TransactionSynchronization` 回调，**`afterCommit()` 里才真正发 MQ**；无事务上下文（如演示脚本内部触发）则立即发布（`RabbitEventPublisher.java:24-33`）。`ApInvoiceService.java:284` 等业务服务同样采用此模式。
- 语义：事件只报告「事务确实提交了」的事实；事务回滚则事件根本不会发出，消费者永远看不到半成品状态。代价是发布不参与事务（at-least-once），因此消费侧必须幂等——见下。

### 6.2 事件流：Java → RabbitMQ → 归因

```mermaid
flowchart LR
    A["Java 业务事务<br/>（审批 / 过账 / 发票 / 快照）"] -->|"afterCommit"| B["exchange: erp.events（topic）"]
    B -->|"erp.po.approved"| Q["queue: agent.attribution"]
    B -->|"erp.grn.posted"| Q
    B -->|"erp.invoice.received"| Q
    B -->|"erp.stock.snapshot"| Q
    Q --> C["consumer.py：<br/>信封校验 → event_id 幂等去重"]
    C --> D["rules.py：RuleEngine.evaluate<br/>SQL 规则筛（确定性）"]
    D -->|"命中才进入"| E["LangGraph 归因子图<br/>（attribution_max_steps=6）"]
    E --> F["归因报告落库<br/>MCP 资源 erp://report/attribution/{id}"]
```

- **消费语义**：`app/events/consumer.py` 声明 durable 队列 `agent.attribution`，按 4 个 routing key 绑定到 topic 交换机 `erp.events`；信封非法 → 丢弃（ack）；`event_id` 已处理过 → 跳过（幂等）；处理失败 → `nack(requeue=True)` 重投，重投仍失败的永久性错误（`PermanentEventError`）丢弃并记日志，避免毒消息堵死队列；qos prefetch=1 保证顺序与背压。
- **规则引擎**：`rules.py` 中每条规则是「（事件， 只读连接）→ RuleHit 列表」的纯函数，便于逐条穷举测试；finding 只描述事实（谁、多少、超了多少），解释留给归因子图。代表性阈值：R1 交付风险（逾期未收齐 `warn`、临期 3 日内 `info`）、呆滞批次（180 天未动，`critical`）、库存环比降幅超 60% 且金额超 5000（`R5_DROP_RATIO = 0.4`）、发票差异金额 ≥ 500 元（VARIANCE `warn` / EXCEPTION `critical`）。
- **severity 三档**：`info | warn | critical`（`RuleHit.severity`），与报告展示、`visible_to_roles` 角色可见性一起构成巡检结果的分发策略。
- **确定性优先**：规则不命中就不启动 LLM 子图——成本可控、结果可复现，这是「确定性流水线与 Agent 循环分界」原则的落地。

### 6.3 为什么用事件而不是同步调用

业务事务（Java）与智能分析（Python）故障域隔离（分进程的另一面）；业务峰值时归因可以滞后消费；新增巡检规则只改 Python 侧，业务代码零改动。
