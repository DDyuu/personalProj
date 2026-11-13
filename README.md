# ERP + AI Agent 平台

把 AI 能力（自然语言取数、单据智能录入、异常巡检归因、多步业务追踪）嵌进一个窄而深的传统 ERP（采购 → 收货 → 库存 → 应付付款）流程的项目。交付形态为 C/S：Electron 桌面客户端 + 两个服务进程（Java 业务服务、Python AI 服务）+ PostgreSQL / RabbitMQ。

定位：个人作品集 / 毕业设计，重点展示「Agent-ready 架构」的设计判断力——读写分离、权限三档、Agent 不自动执行写操作、确定性流水线与 Agent 循环的分界。

## 核心亮点

1. **Agent 不直连业务表**：Agent 数据库账号只有 `sem` 语义视图的读权限，业务 schema `erp` 对其完全不可见；`sem` 是唯一读取入口，口径由视图统一收敛。
2. **行级数据权限贯穿到底**：JWT 中的数据权限（全部 / 按部门）从桌面端登录一路传递到 SQL——Java 侧按部门过滤查询，`sem` 视图输出 `dept_id` 列，MCP 工具在执行前注入行级谓词，Agent 永远只看得到自己权限范围内的行。
3. **列级敏感白名单**：`meta.column_catalog.is_sensitive` 标记敏感列（如金额类），语义目录与 MCP 资源在向模型暴露结构前就剔除敏感列，工具返回结果同样脱敏。
4. **写操作不交给模型**：Agent 侧没有业务表写权限，写通道只有一条——调用 Java 工具 API 创建「草稿 / 待确认动作」，由人在桌面端确认后才进入真实业务事务；应付三单匹配的 5% / 10% 价差阈值写死在 Java 确定性代码里，不交给模型判断。
5. **确定性流水线与 Agent 循环分界**：异常归因先用 SQL 规则引擎做确定性筛选，命中才进入 LangGraph 归因子图；单据抽取先走规则校验与主数据映射，LLM 只负责抽取本身。
6. **可验证的评测证据**：Java 单测 147 个用例、Python 单测 321 个用例（7 个集成用例默认跳过，连真实库时全部执行），另有助手 10/10、归因 10/10、抽取 8/8、追踪 6/6、供应商风险 5/5 五套离线评测脚本。

## 功能总览

桌面端采用「中间业务 + 右侧 Agent」的双层结构：中间是传统 ERP 业务（工作台、采购订单、收货管理、库存查询、应付发票），右侧是常驻的 Agent 停靠栏（问数 / 助手 / 追踪），单据录入、对话录入、供应商风险以全屏弹层打开。业务数据接口位于 `/api/biz/**`，与 `/api/agent/**` 分属两条通道。

| 里程碑 | 能力 | 关键路径 | 演示 / 验证方式 |
|---|---|---|---|
| M0 | 基础 ERP：主数据、采购订单、收货、批次库存 | `erp-base` / `erp-trade` / `erp-stock` 模块 | REST API + 演示数据（`deploy/seed/generate.py`） |
| M1a/M1b | NL2SQL 语义取数服务、采购助手（LangGraph ReAct，SSE 流式输出）、JWT 认证、Electron 桌面端 | `agent-svc/app/semantic`、`app/assistant`、`desktop/` | 桌面端「智能问数」「采购助手」页签 |
| M2 | MCP Server（Streamable HTTP，挂载于 `/mcp`） | `agent-svc/app/mcp`（tools / resources / server 三层） | MCP 工具清单见 `erp://contract/tools` 资源 |
| M3 | 异常巡检归因：事件 → 规则筛 → 归因子图 → 报告 | `agent-svc/app/attribution`、`app/events` | `python deploy/demo_m3.py` |
| M4 | 送货单据抽取 → 人工确认 → GRN 过账（含对话式 HITL 录入） | `agent-svc/app/entry`、`erp-trade` 的 `GrnPostService` | `python deploy/demo_m4.py` |
| M5 | 多步业务追踪（PO 卡在哪、库存去向），行级权限贯穿 | `agent-svc/app/track` | 桌面端「业务追踪」页签 |
| M6 | 应付三单匹配闭环：发票登记、暂估生成与结算 | `erp-ap` 的 `ApInvoiceService` / `ApMatchPolicy` | `python deploy/demo_m6.py` |
| M7 | 供应商风险复核：指标 → 规则判定 → Agent 调查 → 报告入库，支持手动与事件自动触发 | `agent-svc/app/supplier_risk`、`erp-agent-gateway` 报告接口 | `python deploy/demo_supplier_risk.py` |

## 架构总览

```mermaid
flowchart LR
    UI["桌面端 Electron + Vue3<br/>智能问数 / 采购助手 / 单据录入 / 对话录入<br/>业务追踪 / 应付匹配 / 供应商风险"]
    JAVA["Java 后端 erp-admin :8080<br/>业务事务 / RBAC / 待确认动作 / 事件发布"]
    SVC["AI 服务 agent-svc :8000<br/>FastAPI + LangGraph + MCP"]
    PG[("PostgreSQL 16<br/>erp / sem / meta / kb")]
    MQ[["RabbitMQ erp.events"]]

    UI -- "HTTP + JWT" --> JAVA
    JAVA -- "内网 HTTP + 内部令牌" --> SVC
    JAVA -- "JdbcTemplate / FOR UPDATE 行锁" --> PG
    SVC -- "只读账号：仅 sem / meta / kb" --> PG
    JAVA -- "事务 afterCommit 发布领域事件" --> MQ
    MQ -- "erp.po.approved / erp.grn.posted<br/>erp.invoice.received / erp.stock.snapshot" --> SVC
```

深度设计说明见 [docs/architecture.md](docs/architecture.md)，总设计文档见 [docs/superpowers/specs/2026-11-10-erp-agent-platform-design.md](docs/superpowers/specs/2026-11-10-erp-agent-platform-design.md)。

## 技术栈

| 层 | 技术 |
|---|---|
| Java 后端 | Java 17、Spring Boot 3.3.5、MyBatis-Plus、Spring Security + JWT、JdbcTemplate、Maven 多模块 |
| AI 服务 | Python 3.11+、FastAPI、MCP、LangGraph、sqlglot、psycopg 3、aio-pika |
| 数据库 | PostgreSQL 16（pgvector、pg_trgm）、RabbitMQ 3.13 |
| 桌面端 | Vue 3、Vite、Element Plus、Electron |
| 部署 | Docker Compose（4 个服务：postgres / rabbitmq / erp-admin / agent-svc） |

## 快速开始

前置：Docker Desktop、JDK 17 + Maven、Python 3.11+、Node.js。

### 方式 A：全容器一键启动（演示最快路径）

```powershell
cd deploy
Copy-Item .env.example .env      # 本地演示用默认密码即可
docker compose up -d             # postgres / rabbitmq / erp-admin / agent-svc / desktop-web
```

PostgreSQL 首次启动会把 `deploy/initdb` 挂载到 `/docker-entrypoint-initdb.d`，按文件序号（`00_extensions` → `01_schemas` → `10_base` ~ `22_catalog_seed` → `30_kb`）自动建库。若库是旧版本建的，需要补跑新增脚本，例如：

```powershell
docker exec erp-postgres psql -U erp_admin -d erp -f /docker-entrypoint-initdb.d/17_agent_report.sql
```

全部容器起来后，浏览器直接访问 `http://127.0.0.1:5173`（nginx 托管渲染层并反代 `/api`，无需 Electron），或继续用 Electron 桌面端连接 `http://127.0.0.1:8080`。

> 采购助手、供应商风险等 Agent 能力需要真实模型。全容器启动时可在 `deploy/.env` 填写
> `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`，或在启动前通过环境变量注入；
> 留空时 Agent 使用 FakeLLM：采购助手返回 503，其余能力仍会生成兜底报告。

### 方式 B：本地开发模式（Java / agent-svc / 桌面端分开跑）

```powershell
# 1. 中间件
cd deploy
Copy-Item .env.example .env
docker compose up -d postgres rabbitmq
cd ..

# 2. Java 后端（默认配置与 .env.example 默认值一致，无需额外环境变量）
mvn -f erp/pom.xml -q -DskipTests package
java -jar erp/erp-admin/target/erp-admin-1.0.0.jar

# 3. AI 服务（新开终端，在 agent-svc 目录下）
cd agent-svc
pip install .
$env:MQ_HOST = "127.0.0.1"; $env:MQ_PASSWORD = "change_me_mq"   # 不设置则不启动事件消费者
uvicorn app.main:app --port 8000

# 4. 桌面端（新开终端）
cd desktop
npm install
npm run start        # 先 vite build 渲染层，再启动 Electron
```

> 桌面端调试技巧：`npm run dev:renderer` 启动 Vite（127.0.0.1:5173），再设置环境变量 `ELECTRON_RENDERER_URL=http://127.0.0.1:5173` 后运行 `npx electron .` 即可加载热更新页面。

启动完成后打开桌面端，使用本地账号 `admin / admin123` 登录（对应 `POST /api/auth/login`，返回 JWT）。

## 演示脚本

四个脚本均在仓库根目录运行，前置条件见各文件 docstring。若库中还没有演示数据，先用种子脚本生成 12 个月的采购 / 收货 / 库存数据：

```powershell
python deploy/seed/generate.py --dsn "postgresql://erp_admin:change_me_admin@localhost:5432/erp"
```

| 脚本 | 前置 | 流程一句话 |
|---|---|---|
| `deploy/demo_m3.py` | 全容器已起（compose 四个服务），依赖 `httpx` | 业务动作（PO 审批 / GRN 过账）→ 领域事件 → 规则筛命中 → LangGraph 归因子图 → 归因报告入库。`--dry-run` 只做环境检查 |
| `deploy/demo_m4.py` | erp-postgres / rabbitmq 容器 + 本机 Java、agent-svc；库中有一张 APPROVED 且未收齐的采购订单 | 生成送货单文本 → AI 抽取 → 人工确认 → 生成 GRN DRAFT → 过账入库；再演示一张超收 1000 倍的单据被阻断 |
| `deploy/demo_m6.py` | erp-postgres / rabbitmq 容器 + 本机 Java；库中有已收货未开票的采购行 | 生成当月暂估 → 登记价差一致发票（MATCHED，并结算暂估）→ 登记价差 +6% 发票（VARIANCE）→ 再次生成暂估（幂等）→ 查询汇总 |
| `deploy/demo_supplier_risk.py` | 全容器已起 + 本机 Java、agent-svc；库中有采购/收货数据 | 风险列表 → 手动复核 → 二次复核验证幂等 → 登记 +8% 价差发票 → 轮询事件自动复核报告。`--skip-event` 只跑手动链路 |

```powershell
pip install httpx                # 仅 demo_m3 / demo_supplier_risk 需要
python deploy/demo_m3.py         # 归因全链路
python deploy/demo_m4.py         # 抽取 → 确认 → 过账 + 超收阻断
python deploy/demo_m6.py         # 三单匹配 + 暂估闭环
python deploy/demo_supplier_risk.py  # 供应商风险手动 + 事件自动复核
```

> 供应商风险的列表与手动复核要求「全部数据权限」（admin / 有全量范围的角色）；
> 采购员（buyer）只能查看 `visible_to_roles` 包含 buyer 的历史报告，这是有意的权限边界。

## 测试与评估

```powershell
# Java 单测（147 个用例）
cd erp
mvn -q test
cd ..

# Python 单测（321 个用例；7 个集成用例在无库时自动跳过）
cd agent-svc
pip install ".[dev]"
python -m pytest -q
```

连接容器内数据库后，7 个集成用例会实际执行（容器默认把 5432 映射到 15432）：

```powershell
$env:AGENT_TEST_RO_DSN='postgresql://erp_agent_ro:change_me_ro@127.0.0.1:15432/erp'
$env:KB_TEST_RO_DSN='postgresql://erp_agent_ro:change_me_ro@127.0.0.1:15432/erp'
$env:KB_TEST_RW_DSN='postgresql://erp_kb_rw:change_me_kb@127.0.0.1:15432/erp'
python -m pytest -q
```

五套离线评测（在 `agent-svc` 目录下运行；追踪评测需要数据库已初始化）：

```powershell
python -m eval.run_assistant_eval      # 助手 10/10
python -m eval.run_attribution_eval    # 归因命中 10/10
python -m eval.run_entry_eval          # 抽取 8/8
python -m eval.run_track_eval          # 追踪 6/6
python -m eval.run_supplier_risk_eval  # 供应商风险规则/兜底报告 5/5
```

## 目录结构

```
personalProj/
├─ erp/                     # Java 后端（Maven 多模块）
│  ├─ erp-common/           # 领域事件等公共设施
│  ├─ erp-base/             # 主数据：物料 / 供应商 / 客户 / 仓库
│  ├─ erp-trade/            # 采购订单、收货单（GRN 过账与超收阻断）
│  ├─ erp-stock/            # 批次库存、库存流水、每日快照
│  ├─ erp-ap/               # 应付：发票、三单匹配、暂估
│  ├─ erp-agent-gateway/    # Agent 工具适配层、事件发布、审计
│  └─ erp-admin/            # 聚合启动模块 + RBAC/JWT（端口 8080）
├─ agent-svc/               # Python AI 服务（FastAPI）
│  ├─ app/mcp/              # MCP Server：tools / resources / server
│  ├─ app/semantic/         # 语义层：目录召回、SQL guard、行级 scope、执行器
│  ├─ app/entry/            # 单据抽取：OCR / LLM / 校验 / 主数据映射
│  ├─ app/attribution/      # 归因规则引擎 + LangGraph 子图
│  ├─ app/track/            # 多步业务追踪子图
│  ├─ app/assistant/        # 采购助手（LangGraph ReAct + 工具白名单）
│  ├─ app/supplier_risk/    # 供应商风险：规则判定 + Agent 调查 + 事件触发
│  ├─ app/events/           # RabbitMQ 事件消费
│  ├─ app/kb/               # 制度 / 案例知识库（pgvector）
│  └─ eval/                 # 端到端评测脚本
├─ desktop/                 # Electron + Vue3 桌面客户端（业务主体 + 右侧 Agent 停靠栏）
└─ deploy/                  # docker-compose、两个业务镜像 Dockerfile、nginx 配置、initdb、演示脚本
```
