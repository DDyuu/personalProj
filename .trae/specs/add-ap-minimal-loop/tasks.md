# Tasks

- [x] Task 1: 数据库迁移与语义视图
  - [x] 新增 `deploy/initdb/19_ap.sql`：`erp.ap_invoice`、`erp.ap_invoice_line`、`erp.ap_match`、`erp.ap_accrual` 四表与索引
  - [x] 新增 `sem.v_ap_invoice`、`sem.v_ap_invoice_match`、`sem.v_ap_accrual`，均输出 `dept_id` 供行级权限注入
  - [x] 写入 `meta.table_catalog` / `meta.column_catalog` 种子（`ON CONFLICT DO NOTHING`）
  - [x] 授权：3 个 `v_ap_*` 给 `erp_agent_ro`；补 `GRANT SELECT ON erp.st_movement TO erp_agent_ro`
  - [x] 新环境 `docker compose down -v && up -d` 与已有库 `psql -f` 两条路径验证

- [x] Task 2: `erp-ap` 模块骨架与匹配策略
  - [x] `erp/pom.xml` 增加 `<module>erp-ap</module>`；`erp/erp-admin/pom.xml` 增加 `erp-ap` 依赖
  - [x] 新增 `erp/erp-ap/pom.xml`（依赖 `erp-common`、`spring-boot-starter-web`、`spring-boot-starter-jdbc`、测试依赖）
  - [x] `com/erp/ap/invoice/ApMatchPolicy.java`：纯函数逐行判定 `MATCHED / PRICE_VARIANCE / QTY_OVER / NO_RECEIPT / NO_PO_LINE`，阈值 5%/10%
  - [x] `com/erp/ap/invoice/ApMatchPolicyTest.java` 覆盖正常、价差、超开、未收货、无 PO 行、金额舍入

- [x] Task 3: 发票与暂估仓储、服务、事件
  - [x] `ApInvoiceRepository` / `JdbcApInvoiceRepository`：PO/PO 行锁、累计已开票、发票与匹配写入、详情查询、放行
  - [x] `ApAccrualRepository` / `JdbcApAccrualRepository`：按截止日汇总已收未开、按期间幂等写入、结算
  - [x] `ApInvoiceService`：登记事务（重复/供应商/PO 状态校验 → 写头行 → 匹配 → 状态 → 结算暂估 → 发布事件）
  - [x] `ApAccrualService`：生成（`OPEN` 才更新）、列表
  - [x] 事件 `erp.invoice.received`（`DomainEvent.draft`，payload 含 invoiceId/invoiceNo/supplierId/poNo/matchStatus/amountTotal）
  - [x] `ApInvoiceServiceTest` / `ApAccrualServiceTest` 使用内存 Fake 仓储与 Fake `EventPublisher`

- [x] Task 4: REST 接口
  - [x] `ApInvoiceController`：`GET /api/ap/invoices`、`GET /api/ap/invoices/{id}`、`POST /api/ap/invoices`、`POST /api/ap/invoices/{id}/approve`
  - [x] `ApAccrualController`：`POST /api/ap/accruals/generate`、`GET /api/ap/accruals`
  - [x] 错误映射：404 不存在、409 重复/重复放行、422 参数与业务校验
  - [x] `ApInvoiceControllerTest` 覆盖参数校验与错误码

- [x] Task 5: Agent 只读能力
  - [x] `agent-svc/app/mcp/query.py` 白名单增加 3 个 `v_ap_*` 视图
  - [x] `agent-svc/app/mcp/tools.py` 新增 `get_ap_invoice(invoice_no)`、`list_ap_accruals(period, status=None)`，`TOOL_RISK` 为 `READ`
  - [x] `agent-svc/app/mcp/resources.py` 新增 `erp://ap/invoice/{invoice_no}`
  - [x] `tests/test_mcp_ap.py` 覆盖工具返回、权限谓词注入、空结果

- [x] Task 6: 归因财务视角（可选）
  - [x] `app/attribution/rules.py` 新增 `invoice_rule(event)`：`VARIANCE` 且 `abs(amountDiff) >= 500` 命中；`EXCEPTION` 直接命中
  - [x] `app/events/consumer.py` 新增 `erp.invoice.received` 分支，复用既有归因服务
  - [x] `app/attribution/service.py` 将 `invoice_variance` 归入可解释结论，`visible_to_roles` 含 `finance`
  - [x] `tests/test_attribution_ap.py` 覆盖命中/不命中/事件路由

- [x] Task 7: 桌面端应付页签
  - [x] `desktop/src/api.js`：发票列表/详情/登记/放行、暂估列表/生成
  - [x] `desktop/src/views/ApView.vue`：发票列表、登记对话框、匹配明细（差异分级配色）、放行、暂估面板
  - [x] `desktop/src/App.vue` 新增「应付匹配」页签
  - [x] `npm run build:renderer` 通过

- [x] Task 8: 演示与全量回归
  - [x] `deploy/demo_m6.py`：登录 → 登记匹配发票 → 登记价差发票 → 生成暂估 → 查询暂估合计
  - [x] `cd erp && mvn -q test` 全绿
  - [x] `cd agent-svc && python -m pytest -q` 全绿
  - [x] 三个既有 eval 不回退：attribution 10/10、entry 8/8、track 6/6
  - [x] 全程未执行任何 git 命令

# Task Dependencies
- Task 2 依赖 Task 1 的表结构（编译期不依赖，联调依赖）
- Task 3 依赖 Task 2 的匹配策略与仓储接口
- Task 4 依赖 Task 3 的服务
- Task 5 依赖 Task 1 的视图
- Task 6 依赖 Task 5 的工具与 Task 3 的事件
- Task 7 依赖 Task 4 的接口
- Task 8 依赖 Task 1-7
