# 供应商风险复核实现计划

## Context

现有归因链路已经能对单张 PO、收货单、发票分别触发风险规则，但缺少**供应商维度**的横向复核：同一供应商的交期、价格、发票问题分散在多条报告里，无法形成"这家供应商整体风险如何、下一步怎么处置"的结论。

目标：新增"供应商风险复核"能力，支持两种触发方式：

1. **手动复核**：桌面端供应商列表 → 一键复核，生成风险报告；
2. **事件自动触发**：发票差异/异常、收货价格偏差事件到达时，自动对该供应商做一次复核。

报告复用 `erp.agent_report` 存储与角色可见性，桌面端新增"供应商风险"页签。

## 风险口径

**数据来源**（全部只读、固定参数化 SQL）：

- 供应商主数据：`erp.md_supplier`
- 采购/收货：`erp.po_order`、`erp.po_line`、`erp.grn_receipt`、`erp.grn_line`
- 发票：`sem.v_ap_invoice`（有 supplier_code/status/variance_count/exception_count）
- 制度：`POL-SUP-001 6.1`、`POL-PUR-001 3.2 / 4.1`

**指标与阈值**（与制度条款对齐）：

| 维度 | 指标 | warn | critical |
|---|---|---|---|
| 交付 | 及时率 | < 80% | < 70% |
| 交付 | 最大逾期天数 | ≥ 5 天 | ≥ 15 天 |
| 价格 | 收货价偏差 | ≥ 5% | ≥ 10% |
| 发票 | 差异/异常张数 | 差异 ≥ 1 | 异常 ≥ 1 |

- 风险分：及时率 40 分 + 逾期 20 分 + 价格 20 分 + 发票 20 分，clamp 0–100。
- 严重度取各维度最高档；无采购记录的供应商不进入列表，复核返回 400。

## 实现步骤

### 1. Python 数据与规则

新增 `agent-svc/app/supplier_risk/`：

- `repository.py`：
  - `list_suppliers(days, limit)`：按期间聚合 PO 数、及时率、逾期数、最大逾期天数、价格偏差笔数/最大偏差、发票差异/异常数、采购金额。
  - `supplier_metrics(code, days)`：同一口径 + PO/GRN/发票明细样本（各 ≤10 条），供 Agent 调查。
  - 全部使用只读连接和参数化 SQL；金额只返回给有全量权限的调用方。
- `rules.py`：
  - `assess(metrics)` 纯函数，输出 `risk_score/risk_level/reasons/finding`。
  - `fallback_report(metrics, policies)`：LLM 失败时仍能产出确定性报告与制度引用。
- `tools.py`：
  - `get_supplier_profile()`、`get_delivery_samples()`、`get_price_samples()`、`get_invoice_samples()`、`search_policy()`、`search_cases()`。
  - 数据工具只返回预处理好的指标切片，不接受 SQL。
- `graph.py`：复制归因图的 think → act → synthesize → self_check 结构，使用供应商专用 prompt；`self_check` 增加"建议必须含 POL- 编号"。
- `service.py`：
  - `review(supplier_code, days, user_id, event_id=None, trigger=None)`：计算指标 → 规则判定 → Agent 调查 → 校验 → 写报告。
  - `list_suppliers` / `list_reports`。
  - 报告 payload：`event_type=supplier.risk.review`、`rule_code=S1_SUPPLIER_RISK`、`aggregate_id=supplier_code`、`visible_to_roles=["buyer","purchase_manager","finance"]`。
  - 幂等：手动同日同供应商同周期用 UUIDv5；事件触发用 `event_id + supplier_code` 生成 UUIDv5；Java 返回 `inserted=false` 时回读已有报告。
  - 审计：手动 `mode=interactive`、自动 `mode=scheduled`，记录工具调用并 finish。

### 2. Agent prompt 与技能

新增 `agent-svc/skills/supplier_risk/SKILL.md`：

- 角色：供应商风险复核员；
- 必读指标表、历史 PO/GRN/发票样本、制度条款；
- 只允许建议：催告、升级采购主管、下调分配比例、启动替换评估、财务复核；
- `suggested_action` 必须引用 `POL-SUP-001 6.1` / `POL-PUR-001 3.2` / `4.1`；
- 禁止编造数量、金额和条款。

### 3. Python HTTP 入口

新增 `agent-svc/app/api/supplier_risk.py`，`main.py` 注册：

- `GET /supplier/risk/suppliers?days=180&limit=50`
- `POST /supplier/risk/review`：`{supplier_code, period_days, user_id, roles}`
- `GET /supplier/risk/reports?role=admin&limit=20`：直接读 `erp.agent_report`，admin 看全部，其他角色按 `visible_to_roles` 过滤。
- 校验内部 token、user_id、roles 至少包含 `admin` 或 `purchase_manager`；supplier_code 合法。

### 4. 事件自动触发

新增 `agent-svc/app/supplier_risk/trigger.py`：

- `maybe_review_supplier(envelope)`：
  - `erp.invoice.received` 且 `matchStatus in (VARIANCE, EXCEPTION)` → 通过 invoice_no 查 supplier_code，触发复核；
  - `erp.grn.posted` 且任一 `grnUnitPrice` 相对 `poUnitPrice` 偏差 >5% → 通过 grn_no 查 supplier_code，触发复核。
- `handle_with_supplier_review(envelope)`：先调用现有 `AttributionService.handle_event`，再 best-effort 触发供应商复核；复核失败只记日志，不影响主事件消费。
- `main._start_consumer_task` 改用该组合 handler。
- 自动报告带 `trigger` 证据（发票号/收货单号），便于区分。

### 5. Java BFF

- 新增 `SupplierRiskClient`：`SimpleClientHttpRequestFactory`，connect 3s / read 120s，转发 `/supplier/risk/*`。
- 新增 `SupplierRiskController`：
  - `GET /api/agent/supplier-risk/suppliers`、`POST /review`：要求 `data_scope=all`（供应商级跨部门数据），否则 403；
  - `GET /api/agent/supplier-risk/reports`：任意已登录用户，按角色透传（admin → admin，其余取 roleKeys 第一个）；
  - 注入 userId/roles，覆盖请求体中的权限字段。
- 错误映射：下游 400/403/422 原样保留，连接失败 502。

### 6. 桌面端

- `desktop/src/api.js`：`listSupplierRisk`、`reviewSupplierRisk`、`listSupplierRiskReports`。
- 新增 `desktop/src/views/SupplierRiskView.vue`：
  - 周期选择（90/180/365 天）；
  - 供应商表：及时率、逾期数、价格偏差、发票差异、采购金额、风险等级、复核按钮；
  - 报告卡片：severity、finding、evidence、hypotheses、suggested_action、生成时间；
  - 历史报告列表，点击查看；admin 可见全部。
- `App.vue` 新增"供应商风险"页签。

## 涉及文件

**新增（Python）**
- `agent-svc/app/supplier_risk/{__init__,repository,rules,tools,graph,state,service,trigger}.py`
- `agent-svc/app/api/supplier_risk.py`
- `agent-svc/skills/supplier_risk/SKILL.md`
- `agent-svc/tests/test_supplier_risk_{rules,service,api,trigger}.py`

**修改（Python）**
- `agent-svc/app/main.py`（注册路由、替换消费者 handler）
- `agent-svc/app/config.py`（`supplier_risk_days`、阈值、`supplier_risk_max_steps`）

**新增（Java）**
- `erp/erp-admin/src/main/java/com/erp/admin/agent/SupplierRiskController.java`
- `erp/erp-admin/src/main/java/com/erp/admin/agent/SupplierRiskClient.java`
- `erp/erp-admin/src/test/java/com/erp/admin/agent/SupplierRiskControllerTest.java`

**修改（桌面端）**
- `desktop/src/views/SupplierRiskView.vue`（新增）
- `desktop/src/api.js`
- `desktop/src/App.vue`

## 验证

```powershell
cd c:\Users\sunji\Desktop\personalProj\agent-svc
python -m pytest tests/test_supplier_risk_rules.py tests/test_supplier_risk_service.py tests/test_supplier_risk_api.py tests/test_supplier_risk_trigger.py -q
python -m pytest -q

cd c:\Users\sunji\Desktop\personalProj\erp
mvn -q -pl erp-admin -am "-Dtest=SupplierRiskControllerTest" "-DfailIfNoTests=false" "-Dsurefire.failIfNoSpecifiedTests=false" test

cd c:\Users\sunji\Desktop\personalProj
npm --prefix desktop run build:renderer
```

真实 E2E：

1. admin 登录 → "供应商风险" → 选择一家有逾期/价差的供应商 → 复核 → 看到 finding/evidence/action；
2. 再次点击复核（同日同周期）→ 返回同一报告，不新增 `erp.agent_report`；
3. 触发一次 `erp.invoice.received` VARIANCE/EXCEPTION → 消费者自动生成该供应商报告，且主归因报告仍正常；
4. 检查 `erp.agent_run` 状态已收尾、`erp.agent_report.event_type='supplier.risk.review'` 可见性正确；
5. 采购员访问供应商列表应得到 403（跨部门数据），但仍可查看 `visible_to_roles` 包含 buyer 的历史报告。

验收标准：

- 四类风险指标与制度阈值一致；
- 无数据不误报，空供应商不进入列表；
- LLM 失败仍产出确定性兜底报告；
- 自动触发失败不影响主事件消费；
- 报告不重复、权限可见性正确。

## 风险与取舍

- **权限**：供应商指标跨部门，手动复核仅 admin/all scope；自动报告写入 buyer/purchase_manager/finance 可见。
- **金额敏感**：列表返回采购金额仅限 all scope；报告 finding 不写具体金额，证据只引用单号与比例。
- **口径**：及时率按首次收货日期计算；未收货且已过期的 PO 计入逾期，不进入及时率分母（与 `v_supplier_perf` 口径一致）。
- **重复报告**：手动按日 UUIDv5、自动按事件 UUIDv5；Java 唯一键兜底。
- **LLM 失败**：self_check 不通过或调用异常时使用确定性报告，不阻塞接口。
- **自动触发成本**：仅发票差异/异常和收货价差事件触发，避免每个事件都调用模型。
