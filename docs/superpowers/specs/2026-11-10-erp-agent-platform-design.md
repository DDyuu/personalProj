# ERP + AI Agent 平台设计

日期：2026-11-10
状态：待评审
定位：个人作品集 / 毕业设计项目。交付形态为 C/S（Electron 客户端 + 服务端），目标是通过一个窄而深的传统 ERP + 四个 AI 场景，展示「Agent-ready 架构」的设计判断力。

---

## 1. 目标与非目标

### 目标

1. 构建一个可运行的采购到入库 ERP 主线，覆盖主数据、采购订单、收货、批次库存。
2. 在同一套底座上交付四个 AI 场景：自然语言取数、单据智能录入、异常巡检归因、多步业务追踪。
3. 展示关键架构判断：读写分离、权限三档、Agent 不自动执行写操作、确定性流水线与 Agent 循环的分界。
4. 提供可验证的评测证据（NL2SQL 准确率、越权拦截率、归因命中率）。

### 非目标

- 不做完整 ERP：不实现生产、成本核算、总账与财务报表；采购到应付的最小闭环列为可选里程碑 M6。
- 不做销售全流程：销售订单表仅用于生成演示数据，只读。
- 不做多租户、不做国际化、不做移动端。
- 不引入独立向量库组件：制度知识库与归因案例的向量检索使用 PostgreSQL 的 `pgvector` 扩展（512 维，HNSW 索引），详见 5.4；物料模糊匹配用 `pg_trgm`；语义层 schema 召回用全文检索。
- 不接入真实 OCR 云服务：使用 PaddleOCR 本地推理。
- 不实现复杂审批引擎：HITL 用「待确认动作」一张表表达。

---

## 2. 总体架构

两个服务进程，一个客户端，两个中间件，互不嵌套。交付形态为 C/S，不提供独立的 Web 客户端。

| 组件 | 技术 | 职责 |
|---|---|---|
| `erp-admin` | Spring Boot 3 + RuoYi-Vue3 + MyBatis-Plus | 业务事务、RBAC、行级权限、审计写入、语义视图维护 |
| `agent-svc` | Python 3.11 + FastAPI + LangGraph | 意图路由、SQL 生成与校验、归因、编排、MCP Server/Client |
| `erp-desktop` | Electron + Vue3 + Element Plus | 唯一客户端：业务界面、Agent 对话入口、草稿确认页、系统通知、本地文件与打印（见第 16 节） |
| PostgreSQL | 16 + pg_trgm | 业务库、语义层、元数据、审计 |
| RabbitMQ | 3.13 | 领域事件、巡检触发 |

### 2.1 关键决策：读写分离（ADR-001）

Agent 访问 ERP 有两条完全不同的通道：

- **读通道**：Python 直连 PostgreSQL，使用只读账号，只能访问 `sem` schema，SQL 由 `sqlglot` 校验并注入行级权限谓词。
- **写通道**：只允许调用 Java 侧 HTTP 工具 API，只能创建「草稿」或「待确认动作」，永不直接提交业务单据。

理由：纯 API 读无法支撑自由取数（需要为每种聚合写专用接口）；纯数据库读会让 Agent 看到全部业务表，权限与口径失控。读写分离同时满足自由度与可控性。

`sem` schema 是唯一读取入口，业务表对 Agent 完全不可见。

### 2.2 关键决策：Java 与 Python 分进程（ADR-002）

不把 LangGraph 塞进 Spring Boot。理由：语言生态不通、依赖膨胀、迭代节奏不同、故障域应隔离。代价是多一次跨进程调用，用内网 HTTP 承担。

---

## 3. 模块划分

Java 侧只拆 5 个 Maven 模块。

```
erp/
  erp-admin              启动壳 + RBAC（沿用 RuoYi 数据模型，认证鉴权自研，见 ADR-004）
  erp-base               主数据：物料、供应商、客户、仓库
  erp-trade              采购订单、收货单
  erp-stock              批次库存、库存流水、每日快照
  erp-agent-gateway      Agent 工具 API、审计写入、语义层元数据维护
```

`erp-agent-gateway` 不是业务模块，是「把业务能力翻译成 Agent 可安全使用的工具」的适配层。它同时充当内部工具注册表和对外 MCP Server 的能力来源。

---

## 4. 业务主线与数据模型

主线：供应商 → 采购订单 → 收货单 → 批次入库 → 库存流水 → 每日快照。

### 4.1 主数据

```sql
md_material   (id, code, name, spec, unit, category_id, safety_stock, status)
md_supplier   (id, code, name, contact, payment_terms, status)
md_customer   (id, code, name, status)
md_warehouse  (id, code, name, dept_id, status)
```

### 4.2 采购

```sql
po_order  (id, po_no, supplier_id, order_date, expected_date, status,
           total_amount, dept_id, created_by, created_by_agent)
po_line   (id, po_id, line_no, material_id, qty, received_qty, unit_price, amount)
grn_receipt (id, grn_no, po_id, receipt_date, warehouse_id, status,
             created_by, created_by_agent)
grn_line  (id, grn_id, po_line_id, material_id, qty, batch_no, unit_price)
```

### 4.3 库存

```sql
st_batch     (id, material_id, warehouse_id, batch_no, qty_on_hand,
              unit_cost, in_date, last_move_date)
st_movement  (id, material_id, batch_id, move_type, qty, unit_cost,
              ref_type, ref_id, occurred_at)
st_snapshot  (stat_date, material_id, warehouse_id, qty, amount)
```

`created_by_agent` 是草稿来源标记，前端据此做醒目提示。

### 4.4 Agent 元数据

```sql
meta.table_catalog   (schema, table_name, name_cn, description, grain, row_hint)
meta.column_catalog  (table_name, column_name, name_cn, synonyms text[],
                      data_type, unit, enum_values jsonb, is_sensitive bool)
meta.metric          (code, name_cn, sql_expr, grain, definition_note)
```

`synonyms` 与 `definition_note` 是取数准确率的主要杠杆：用户说「呆滞库存」，系统叫「长期未动批次」，模型无法凭常识推断。

### 4.5 Agent 审计

```sql
agent_run (
  run_id uuid primary key,
  user_id bigint,
  mode varchar(16),        -- interactive | scheduled | mcp
  intent varchar(64),
  model varchar(64),
  input_tokens int, output_tokens int,
  status varchar(16),      -- running | success | failed | interrupted
  started_at timestamptz, ended_at timestamptz
)

agent_tool_call (
  id bigserial primary key,
  run_id uuid,
  seq int,
  tool_name varchar(64),
  args jsonb,
  result_digest text,
  row_count int,
  duration_ms int,
  risk_level varchar(8),   -- READ | DRAFT | WRITE
  ok boolean,
  error text
)

agent_action (
  id bigserial primary key,
  run_id uuid,
  action_type varchar(64),
  payload jsonb,
  status varchar(16),      -- pending | approved | rejected
  approved_by bigint, approved_at timestamptz
)
```

---

## 5. 语义层

三层结构，缺一不可。

### 5.1 物理视图（`sem` schema，共 8 个）

原则：一个视图 = 一个业务对象的完整画像，而不是一表一视图。

```
sem.v_purchase_order        采购单头 + 供应商名 + 状态名
sem.v_purchase_order_line   行项目 + 物料名 + 已收数量
sem.v_receipt               收货单 + 关联 PO
sem.v_inventory_batch       批次库存 + age_days
sem.v_stock_movement        出入库流水
sem.v_inventory_turnover    按月周转率
sem.v_supplier_perf         交付及时率、合格率
sem.v_material_slow_moving  呆滞物料（连续 90 天零出库）
```

### 5.2 元数据目录

见 4.4。维护方式：由 `erp-agent-gateway` 提供管理接口，初始化时用种子脚本导入。

### 5.3 查询网关（Python 侧）

流程：问题 → 关键词召回 catalog → 只拼 3-5 张命中视图的 schema → 生成 SQL → 校验 → 执行。

校验规则写死在代码里，不交给模型判断：

1. 只允许 `SELECT`。
2. 只允许 `sem.` 前缀。
3. 注入行级权限谓词。
4. 强制 `LIMIT 1000`。
5. 函数黑名单（`pg_sleep`、`pg_read_file`、`lo_import` 等）。

实现要求：使用 `sqlglot` 解析为 AST 后改写，禁止字符串拼接 SQL。这一条是 Prompt 注入防御的核心。

### 5.4 向量检索的使用范围

只有两处使用向量检索，且均不在 Agent 主链路上。

| 用途 | 归属 | 说明 |
|---|---|---|
| 制度条款语义检索 | 知识库 MCP Server 内部 | 让归因结论引用制度原文 |
| 归因历史案例召回 | `agent-svc` 归档模块 | 新异常召回相似的历史结论 |

实现约束：

1. 使用 PostgreSQL 的 `pgvector` 扩展，**不引入独立向量库**。理由：总量在万条以内；与业务同库可同事务写入，避免双写对账；少一个运维组件。
2. 维度 512，模型 `bge-small-zh-v1.5`，通过 ONNX Runtime 推理以降低常驻内存。
3. HNSW 索引，`vector_cosine_ops`。
4. 制度按条款切块，500–800 字，重叠 100 字；禁止整篇入库。
5. 采用混合检索：向量召回与关键词召回各取前 K 后合并。纯向量在专有名词密集的制度场景下弱于关键词。
6. 向量能力封装在知识库 MCP Server 内部，Agent 仅依赖 MCP 工具接口，更换底层实现不影响 Agent。

---

## 6. 权限模型

三个维度，RuoYi 只提供第一个。

| 维度 | 实现位置 | 机制 |
|---|---|---|
| 功能权限 | Java | 沿用 RuoYi 的 RBAC 数据模型（`sys_user` / `sys_role` / `sys_user_role`），认证用 Spring Security + JWT 自研 |
| 行级数据权限 | Python 查询网关 | 从 `sys_role_dept` 取可见部门，改写 SQL 注入 `dept_id IN (...)` |
| 列级权限 | Python schema 裁剪 | 依据 `meta.column_catalog.is_sensitive` 与角色白名单，敏感列不进入生成的 schema |

列级权限选择「不暴露」而非「查询后脱敏」：模型不知道存在这一列，就不可能尝试绕过。

Agent 服务账号是能力上限：只读账号仅具 `sem` 的 `SELECT`，即使 Prompt 注入成功也无法读写业务表。

### 6.1 Agent 两种身份

- **交互式**：`agent-svc` 继承当前登录用户 principal，权限与用户本人完全一致。
- **后台巡检**：使用系统账号执行，产出报告带 `visible_to_roles`，按角色投递。

---

## 7. 四个场景的执行模型

核心判断：四个场景不都是 Agent，其中两个必须是确定性流水线。

| 场景 | 执行模型 | 理由 |
|---|---|---|
| 1 自然语言取数 | 确定性流水线 | 召回→裁剪→生成→校验是固定路径，加循环只增加不确定性与成本 |
| 2 单据智能录入 | 确定性流水线 | 抽取→校验→草稿，固定路径 |
| 3 异常巡检归因 | ReAct 循环（LangGraph 子图） | 需依据中间结果决定下一步查什么 |
| 4 多步业务追踪 | Agent 循环 + 并行分支 | 真正的规划与工具编排 |

### 7.1 场景 1：自然语言取数

```
客户端对话界面 → agent-svc /chat
  → catalog 召回 → 裁剪 schema → LLM 生成 SQL
  → sqlglot 校验 + 注入权限谓词 → PG 只读执行
  → 结果表 + 可展开 SQL + 口径说明
```

产品要求：

- 必须展示生成的 SQL（可折叠）。黑盒取数无法建立信任。
- 结果附口径行，例如 `库存周转率 = 期间出库成本 / 平均库存成本，按月`。
- 校验失败时把错误信息与规则回喂模型重试，最多 2 次（LangGraph 条件边）。
- 空结果时给出「你可能想问的是 X」，而不是直接返回空。

### 7.2 场景 2：单据智能录入

```
上传 PDF/图片 → PaddleOCR → LLM 结构化抽取 → 映射到 PO 行项目
  → 校验（物料匹配 / 单价偏差 / 数量偏差）
  → 生成 DRAFT（created_by_agent=true）→ 差异高亮 → 人工确认 → 正常收货 API
```

规则：

- 物料匹配以 `pg_trgm` 为主：先用 `ILIKE '%关键词%'` 召回（已由 `gin_trgm_ops` 索引支撑），再用 `similarity()` 与 `word_similarity()` 组合排序，候选阈值取 0.25，低于阈值进入人工选择。实测中文物料名在空格与符号差异下 `similarity` 仅约 0.35，原定 0.45 会导致漏召回。
- 单价偏差 > 5% 标黄、> 10% 标红；数量超出 PO 剩余量直接阻断。
- 不做全自动。价值主张是省掉录入工作量，不是省掉人。

### 7.3 场景 3：异常巡检归因

事件只发三个：

| 事件 | 触发 |
|---|---|
| `erp.po.approved` | 交付风险监控 |
| `erp.grn.posted` | 价格/数量异常检测 |
| `erp.stock.snapshot`（每日） | 周转与呆滞巡检 |

消费侧核心判断：不是每条事件都调 LLM。先用 SQL 规则做筛子，命中阈值的才进入 Agent 归因。规则做筛子，模型做解释。

归因输出结构：

```json
{
  "finding": "物料 M-0231 连续 3 个月零出库，库龄 187 天",
  "evidence": [
    {"type": "query", "ref": "v_inventory_batch"},
    {"type": "policy", "ref": "采购管理办法 3.2"}
  ],
  "hypotheses": [
    {"cause": "需求变更导致呆滞", "confidence": 0.6},
    {"cause": "已切换替代料", "confidence": 0.3}
  ],
  "suggested_action": "建议与需求部门确认后申请报废或转售",
  "visible_to_roles": ["purchase_manager", "warehouse_manager"]
}
```

归因是 LangGraph 子图：取数 → 对比历史 → 生成假设 → 引用制度 → 自检 → 输出。

### 7.4 场景 4：多步业务追踪

```
"PO-2024-0157 卡在哪了"
→ 路由 → 规划（PO 状态 / 收货记录 / 库存 / 供应商交付）
→ Send 并行调 3-4 个工具 → 汇总 → 追踪报告
```

状态中保留 `tool_call_history` 支持反思；仅在订单号有歧义时向用户澄清。此场景复用前三个场景的全部工具，最后实施。

---

## 8. Agent 技术选型

### 8.1 必用

- **Function Calling**：全部工具的基础。重点实现并行调用与错误回填。
- **Agent Loop 控制**：最大步数、token 预算、超时、中断恢复。无上限的循环不可接受。
- **ReAct**：在场景 3、4 显式建 `think → act → observe` 节点，不使用 `create_react_agent` 一行封装。

### 8.2 按需

- **Structured Output**：场景 2 与 3 使用 JSON Schema 强约束，失败自动重试一次。
- **Skill 包（按需加载的上下文包）**：

```
agent-svc/app/skills/
  nl2sql/             SKILL.md + 视图白名单 + few-shot + 口径
  doc_extraction/     SKILL.md + 字段映射 + 校验规则
  stock_attribution/  SKILL.md + 归因假设清单 + 阈值
```

按意图路由加载，不使用单一万能 prompt。

- **Eval**：见第 11 节。
- **Tracing**：每步记录 thought/action/observation、耗时、token，落 `agent_tool_call`。

### 8.3 明确不用

- 不引入独立向量库（使用 `pgvector`，见 5.4）。
- 不使用框架的一行式 Agent 封装。
- 不为「用而用」引入多 Agent 协作（当前场景收益为负）。

---

## 9. MCP 设计

只做三个最有价值的部分。

### 9.1 作为能力出口（MCP Server）

一份能力，两种暴露方式：`erp-agent-gateway` 的工具同时注册给内部 Agent 和对外 MCP Server。

```
erp-mcp-server
  tools:
    query_semantic(view, filters, limit)
    get_purchase_order(po_no)
    get_inventory_batches(material_code)
    create_receipt_draft(...)
  resources:
    erp://catalog/tables
    erp://catalog/metrics
    erp://report/attribution/{id}
    erp://audit/runs
```

`resources` 是重点：把数据字典、指标口径、归因报告、审计流水都变成可查询资源，等于把「Agent 是怎么知道的」也暴露出来。大多数 MCP 演示只有 tools。

### 9.2 作为扩展契约

新系统（WMS、财务、电商平台）接入只需实现一个 MCP Server，Agent 与前端零改动。

### 9.3 作为外部能力来源（MCP Client）

`agent-svc` 作为客户端接入「制度知识库 MCP」，使归因的 `suggested_action` 引用制度条款原文，而非模型编造。

### 9.4 硬约束

MCP Server 必须复用同一套 principal 注入与审计，不得开旁路。每个 MCP 请求都要能追溯到具体用户，并写入同一张 `agent_tool_call` 表，`mode='mcp'`。

禁止使用社区现成的 PostgreSQL MCP Server 执行 SQL：它会绕开 sqlglot 校验与权限注入。语义层执行器必须自研。

---

## 10. Docker 拓扑

```yaml
services:
  postgres:     pgvector/pgvector:pg16，初始化脚本建 erp / sem / meta / kb 四 schema 并启用 vector 扩展
  rabbitmq:     3.13-management
  erp-admin:    Java，依赖 postgres + rabbitmq
  agent-svc:    Python，依赖 postgres(只读) + erp-admin + rabbitmq
```

客户端不参与容器编排，以安装包形式分发，通过配置的后端地址接入。

要求：多阶段构建、healthcheck、命名 volume、非 root 运行、`.env` 管理密钥。一条 `docker compose up -d` 起全栈。

---

## 11. 评测方案

没有评测的 Agent 项目无法证明有效。

### 11.1 NL2SQL 评测集

30 条问题，覆盖 8 个视图、3 种角色权限，标注预期结果。

指标：执行成功率、结果正确率、越权拦截率、平均 token 消耗。

验收目标：结果正确率从基线提升到 85% 以上，越权拦截率 100%。

### 11.2 归因评测

10 个已知异常的种子场景（呆滞、交付延误、价格异常），检查是否命中及是否给出可核对的证据。

### 11.3 输出物

评测报告记录每次迭代的准确率变化，作为设计决策的证据。

---

## 12. 目录结构

```
personalProj/
  erp/                        Java 多模块
    pom.xml
    erp-admin/
    erp-base/
    erp-trade/
    erp-stock/
    erp-agent-gateway/
  agent-svc/                  Python 服务
    app/
      api/                    /chat /runs /health
      graph/                  nl2sql / extraction / attribution / tracking
      tools/                  registry / semantic_query / erp_api / knowledge
      semantic/               catalog / guard
      skills/                 三个场景的上下文包
      mcp/                    server / client
      eval/                   dataset.jsonl / run_eval.py
      audit.py
    pyproject.toml
    Dockerfile
  desktop/                    Electron 客户端（唯一交付形态）
    main/                     主进程：窗口、通知、离线缓存
    preload/                  白名单能力桥接
    renderer/                 Vue3 应用（业务界面 + Agent 对话）
    package.json
  deploy/
    docker-compose.yml
    initdb/                   建 schema、种子数据、语义视图
  docs/superpowers/specs/
```

---

## 13. 交付顺序

| 里程碑 | 内容 | 依赖 |
|---|---|---|
| M0 | 底座：模块骨架、PG schema、8 个语义视图、权限注入策略接口、审计表、事件信封契约、docker-compose | — |
| M1 | 场景 1 自然语言取数 + 评测集 + C/S 客户端外壳（Electron + Vue 登录与对话） | M0 |
| M2 | MCP Server（能力出口 + 扩展契约） | M1 |
| M3 | 场景 3 异常归因（RabbitMQ + 规则筛 + ReAct 子图 + 制度 MCP Client） | M2 |
| M4 | 场景 2 单据录入（HITL 闸门 + 结构化抽取） | M3 |
| M5 | 场景 4 多步追踪（并行编排，复用全部工具） | M4 |
| M6（可选） | 应付最小闭环（三单匹配 + 暂估），形成采购到应付的完整业务链 | M1 |
| M7 | C/S 客户端能力完善（系统通知 / 本地文件与打印 / 离线降级 / 安装包） | M3、M4 |

依赖理由：取数把语义层与权限压实；MCP 是语义层的第二张门面；归因验证事件链路与规则筛子；录入验证写操作闸门；追踪复用前三者全部工具。

M6 为追加型，不修改已有模块，这是分域契约设计的收益。M7 在 M1 建立的外壳上补全桌面能力，不改变客户端与服务端的交互方式。

---

## 14. 风险与取舍

| 风险 | 应对 |
|---|---|
| NL2SQL 准确率不达预期 | 投入在 `meta` 字典与 synonyms，而不是换模型；用评测集驱动 |
| OCR 识别质量不稳定 | 演示使用清晰样本；失败路径明确导向人工录入 |
| MCP 认证成为越权入口 | 强制复用 principal 与审计，列为硬约束 |
| 范围膨胀 | 非目标清单即边界；扩展按第 15 节分档推进，禁止跨档跳跃 |
| 答辩现场网络或模型不可用 | 客户端离线降级（16.5）作为主预案，本地小模型与演示录屏作为兜底 |
| 毕设工作量被判定不足 | 以 M6 应付闭环补足业务完整性，并在论文中把评测数据作为独立贡献点 |
| 演示数据不足以体现归因能力 | M0 阶段脚本生成 12 个月采购与库存数据 |

---

## 15. 扩展路线图

5 个模块是**垂直切片**，用于证明架构成立，不是终点。本节定义扩展的顺序与代价，使「不做完整 ERP」成为一个有依据的决策，而不是能力边界。

### 15.1 扩展的前提：先定域间契约

没有契约就扩展，等于每次加域都要回头改已有代码。因此 M0 阶段就要把领域事件信封与规则固化。

**事件信封**

```json
{
  "event_id": "uuid",
  "event_type": "erp.grn.posted",
  "occurred_at": "2026-11-10T10:00:00+08:00",
  "source": "erp-trade",
  "aggregate_id": "GRN20241110001",
  "version": 1,
  "payload": {}
}
```

**已实现事件（3 个）**：`erp.po.approved`、`erp.grn.posted`、`erp.stock.snapshot`。

**预留契约（先定义，等对应域实现后再发布）**：

| 事件 | 所属域 | 用途 |
|---|---|---|
| `erp.invoice.received` | 应付 | 三单匹配、暂估差异 |
| `erp.inspection.completed` | 质量 | 批次放行、不合格追溯 |
| `erp.sales.shipped` | 销售 | 跨域订单追踪 |

**契约规则**

1. 事件只增字段，不改语义；破坏性变更必须升 `version`。
2. 消费方必须幂等，按 `event_id` 去重。
3. 事件是通知，不是命令；消费方失败不阻塞发布方。
4. 每个事件必须有明确的 owning aggregate。
5. 新域只能订阅已有域的事件，**不得反向依赖**。

### 15.2 成本分档

| 档位 | 业务域 | 追加成本 | 对 Agent 的增益 |
|---|---|---|---|
| L1 | 应付（AP） | 低：+1 模块、+2-3 视图、+1 组工具 | 归因多一个财务视角（价差、暂估差异） |
| L1 | 销售订单（转全流程） | 低：+1 模块、+2 视图 | 场景 4 可跨采购与销售追踪 |
| L2 | 质量检验（QM） | 中：+1 模块、+3 视图、批次追溯改造 | 归因可引用质检数据与放行状态 |
| L3 | 生产 / MRP | 高：+2-3 模块、+6-10 视图，需 BOM、工艺路线、提前期、产能 | 新增「缺料」类归因，但需接受事务模型变化 |
| L3 | 成本核算 | 高：接生产报工与物料移动，口径争议大 | 归因可算到毛利 |
| L4 | 总账 / 财务报表 | 极高：独立账套、期间结账、审计要求 | 对当前四个场景无直接增益 |

### 15.3 L3 是分水岭，原因在事务模型

同一个「收货过账」动作，随域增加会牵动的链路数：

| 阶段 | 链路数 | 组成 |
|---|---|---|
| 当前 | 3 | 库存、采购、报表 |
| L1 后 | 4 | + 应付暂估 |
| L2 后 | 5 | + 质量检验任务 |
| L3 后 | 6 | + 成本重算 |

从 3 到 6 的变化不是模块数量，而是**事务模型的变化**：财务通常是独立账套或独立系统，无法用单一数据库事务覆盖，必须引入最终一致性、冲销机制与对账程序。

结论：L1、L2 是线性成本，可以随时加；L3 之后是结构成本，只在明确需要时进入。

### 15.4 扩展时必须满足的架构约束

为不返工，以下四点在 M0 就要落实：

1. **语义视图归属域**：`meta.table_catalog` 增加 `domain` 字段表达归属；视图沿用 `v_<object>` 命名，不为分域重命名已有视图。
2. **工具命名空间化**：工具注册表按域划分前缀（`ap.*`、`qm.*`），避免命名冲突。
3. **权限维度可插拔**：行级权限注入必须实现为策略接口，当前策略为 `dept` 与 `warehouse`；财务域需要新增 `ledger` 策略，不应改动注入逻辑主体。
4. **事件版本兼容**：消费方按 `version` 分流，禁止假设只有当前版本。

---

## 16. 客户端架构（C/S）

### 16.1 定位

本项目唯一交付形态为 C/S：Electron 客户端 + 服务端。不提供独立的 Web 客户端，不使用 nginx 托管前端。

需要先澄清一个容易混淆的点：**本项目是「客户端 + 服务端分离」的 C/S，不是客户端直连数据库的两层 C/S。** 所有业务写操作、权限校验与审计都发生在服务端，客户端只负责界面与本地能力。若客户端可直连数据库，第 6 节的权限体系与第 2 节的读写分离将同时失效。

### 16.2 C/S 带来的三项能力

| 能力 | 对应场景 | 说明 |
|---|---|---|
| 系统通知 | 场景 3 异常巡检 | 后台巡检出结论后主动触达责任人；Web 形态依赖页面常开或轮询 |
| 本地文件与打印 | 场景 2 单据录入 | 拖拽批量导入、调本地打印机输出收货单 |
| 离线降级 | 全部 | 网络或模型不可用时，用本地缓存回放关键流程完成演示 |

系统通知是场景 3 的最后一环：事件驱动产生结论，结论必须主动触达责任人，闭环才成立。

### 16.3 进程结构

```
main（主进程）      窗口生命周期、系统通知、离线缓存、打印
preload（预加载）   白名单能力桥接，上下文隔离
renderer（渲染进程） Vue3 + Element Plus，业务界面与 Agent 对话
```

渲染进程通过 HTTP 访问 `erp-admin` 与 `agent-svc`，不直接访问数据库。

### 16.4 架构约束

1. **禁止通过 IPC 直连数据库或绕过服务端权限体系。** 否则第 6 节的权限设计将被自身打开后门。
2. `preload` 仅暴露白名单能力（通知、文件选择、打印），保持上下文隔离并禁用 `nodeIntegration`。
3. 后端地址可配置，支持本地 `docker compose` 与远程部署两种接入模式。
4. 渲染进程与主进程的通信仅限能力调用，不传递业务数据表结构。

### 16.5 技术要点

- 主进程订阅 `agent-svc` 的通知通道（SSE 或 WebSocket），转换为系统通知；点击通知唤起对应归因报告。
- 离线降级：本地缓存最近 N 次查询结果与演示脚本，网络不可用时切换回放模式，并在界面明确标注「离线演示」。
- 打包为 Windows 免安装版，随项目附件分发。

### 16.6 不做

代码签名、自动更新、多平台打包、托盘常驻、开机自启。这些在作品集中不产生区分度，只消耗精力。

### 16.7 与 Docker 叙事的关系

`docker compose` 负责后端与中间件，客户端以安装包形式独立分发，通过配置的后端地址接入。两者不冲突：容器化解决的是服务端部署一致性，客户端解决的是交互形态与本地能力。

