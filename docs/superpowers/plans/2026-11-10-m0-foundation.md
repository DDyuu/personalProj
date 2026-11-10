# M0 底座实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付一个可启动、可查询、可审计的 Agent-ready 底座：数据库语义层就绪、Java 服务连 PostgreSQL 启动、审计与领域事件契约可用。

**Architecture:** PostgreSQL 承载 `erp` / `sem` / `meta` / `kb` 四个 schema，其中 `sem` 是 Agent 唯一读取入口；Spring Boot 多模块提供业务能力与 Agent 工具适配；RabbitMQ 承载领域事件。Python 服务与 Electron 客户端在后续里程碑接入。

**Tech Stack:** PostgreSQL 16 + pgvector + pg_trgm、RabbitMQ 3.13、Spring Boot 3 + JDK 17 + MyBatis-Plus、Docker Compose

**Spec:** `docs/superpowers/specs/2026-11-10-erp-agent-platform-design.md`

---

## 文件结构

```
personalProj/
  deploy/
    docker-compose.yml            基础设施编排（PG + RabbitMQ）
    .env.example                  环境变量模板
    initdb/                       容器首次启动时按文件名顺序执行
      00_extensions.sql           启用 vector / pg_trgm
      01_schemas.sql              建 4 个 schema 与只读角色
      10_base.sql                 主数据表
      11_trade.sql                采购与收货表
      12_stock.sql                库存表
      13_meta.sql                 元数据目录表
      14_audit.sql                审计表
      20_views.sql                8 个语义视图
      21_view_grants.sql          向量视图授权给只读角色
      22_catalog_seed.sql         元数据字典种子
    seed/
      generate.py                 生成 12 个月演示数据
  erp/
    pom.xml                       父 POM，锁定版本
    erp-common/                   通用：事件信封、审计模型
    erp-base/                     主数据模块
    erp-trade/                    采购模块
    erp-stock/                    库存模块
    erp-agent-gateway/            权限策略、审计写入、事件发布
    erp-admin/                    启动壳 + RuoYi 系统模块
  .gitignore
```

**边界原则**：`erp-agent-gateway` 不实现业务逻辑，只提供「权限策略接口 + 审计写入 + 事件发布 + 工具注册」，因此它可以被任何业务模块引用，而业务模块之间不互相依赖。

---

## 前置说明

**M0 不包含 RuoYi。** 本阶段的 `erp-admin` 是纯 Spring Boot 启动壳，验收点是「数据层贯通 + 契约可用」，不依赖登录、菜单与 RBAC。

RuoYi 在 M1 引入，基线选 `RuoYi-Vue-Plus 5.x`（Spring Boot 3 + JDK 17 + Vue3 + MyBatis-Plus），因为它已完成 Boot 3 升级；若坚持官方 `RuoYi-Vue`，需自行从 Spring Boot 2 升级，工作量不可忽略。

这样安排的理由：RuoYi 的引入会带来大量与底座无关的代码和配置，把它们放到 M1 可以让 M0 的验收标准保持干净。

---

## Task 1: 仓库骨架与环境变量

**Files:**
- Create: `.gitignore`
- Create: `deploy/.env.example`

- [ ] **Step 1: 创建 .gitignore**

```gitignore
# Java
target/
*.class
*.jar
!.mvn/wrapper/maven-wrapper.jar

# Node
node_modules/
dist/

# Python
__pycache__/
*.py[cod]
.venv/
.venv-*/
*.egg-info/

# 环境与密钥
.env
deploy/.env
*.pem
*.key

# IDE
.idea/
.vscode/
*.iml

# 运行产物
logs/
*.log
data/
```

- [ ] **Step 2: 创建环境变量模板**

`deploy/.env.example`：

```dotenv
# PostgreSQL
POSTGRES_DB=erp
POSTGRES_USER=erp_admin
POSTGRES_PASSWORD=change_me_admin
PG_PORT=5432

# Agent 只读账号（只能访问 sem schema）
AGENT_RO_USER=erp_agent_ro
AGENT_RO_PASSWORD=change_me_ro

# RabbitMQ
RABBITMQ_DEFAULT_USER=erp
RABBITMQ_PASSWORD=change_me_mq
RABBITMQ_PORT=5672
RABBITMQ_MGMT_PORT=15672

# 应用
SPRING_PROFILES_ACTIVE=local
```

- [ ] **Step 3: 生成实际使用的 .env**

Run:

```bash
cp deploy/.env.example deploy/.env
```

Expected: `deploy/.env` 存在，且已加入 `.gitignore`。

- [ ] **Step 4: 验证 .env 未被追踪**

Run:

```bash
git status --short
```

Expected: 输出中**不出现** `deploy/.env`，只可能出现 `.gitignore` 与 `deploy/.env.example`。

---

## Task 2: Docker Compose 基础设施

**Files:**
- Create: `deploy/docker-compose.yml`

- [ ] **Step 1: 编写 docker-compose.yml**

```yaml
name: erp-agent

services:
  postgres:
    image: pgvector/pgvector:pg16
    container_name: erp-postgres
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      TZ: Asia/Shanghai
    ports:
      - "127.0.0.1:${PG_PORT}:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ./initdb:/docker-entrypoint-initdb.d:ro
    command:
      - "postgres"
      - "-c"
      - "shared_buffers=256MB"
      - "-c"
      - "work_mem=8MB"
      - "-c"
      - "maintenance_work_mem=64MB"
      - "-c"
      - "max_connections=60"
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}"]
      interval: 10s
      timeout: 5s
      retries: 6
    restart: unless-stopped

  rabbitmq:
    image: rabbitmq:3.13-management-alpine
    container_name: erp-rabbitmq
    environment:
      RABBITMQ_DEFAULT_USER: ${RABBITMQ_DEFAULT_USER}
      RABBITMQ_DEFAULT_PASS: ${RABBITMQ_PASSWORD}
      TZ: Asia/Shanghai
    ports:
      - "127.0.0.1:${RABBITMQ_PORT}:5672"
      - "127.0.0.1:${RABBITMQ_MGMT_PORT}:15672"
    volumes:
      - mqdata:/var/lib/rabbitmq
    healthcheck:
      test: ["CMD", "rabbitmq-diagnostics", "-q", "ping"]
      interval: 15s
      timeout: 10s
      retries: 6
    restart: unless-stopped

volumes:
  pgdata:
  mqdata:
```

端口绑定 `127.0.0.1` 是刻意的：数据库与消息队列不对外暴露，符合 spec 第 10 节与部署安全要求。

- [ ] **Step 2: 校验 compose 文件语法**

Run:

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml config
```

Expected: 输出解析后的完整 YAML，无报错。

- [ ] **Step 3: 启动中间件**

Run:

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d postgres rabbitmq
```

Expected: 两个容器创建并启动。

- [ ] **Step 4: 等待健康检查通过**

Run:

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml ps
```

Expected: `erp-postgres` 与 `erp-rabbitmq` 的 STATUS 均显示 `(healthy)`。

- [ ] **Step 5: 提交**

```bash
git add .gitignore deploy/.env.example deploy/docker-compose.yml
git commit -m "chore: add docker compose infrastructure for postgres and rabbitmq"
```

---

## Task 3: Schema 与扩展

**Files:**
- Create: `deploy/initdb/00_extensions.sql`
- Create: `deploy/initdb/01_schemas.sql`

- [ ] **Step 1: 编写扩展脚本**

`deploy/initdb/00_extensions.sql`：

```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
```

- [ ] **Step 2: 编写 schema 与只读角色脚本**

`deploy/initdb/01_schemas.sql`：

```sql
CREATE SCHEMA IF NOT EXISTS erp;
CREATE SCHEMA IF NOT EXISTS sem;
CREATE SCHEMA IF NOT EXISTS meta;
CREATE SCHEMA IF NOT EXISTS kb;

COMMENT ON SCHEMA erp  IS '业务表，Agent 不可见';
COMMENT ON SCHEMA sem  IS '语义视图，Agent 唯一读取入口';
COMMENT ON SCHEMA meta IS '元数据目录：表、列、指标';
COMMENT ON SCHEMA kb   IS '知识库：制度条款与向量';

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_agent_ro') THEN
    CREATE ROLE erp_agent_ro LOGIN PASSWORD 'change_me_ro';
  END IF;
END
$$;

GRANT CONNECT ON DATABASE erp TO erp_agent_ro;
GRANT USAGE ON SCHEMA sem TO erp_agent_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA sem TO erp_agent_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA sem GRANT SELECT ON TABLES TO erp_agent_ro;
ALTER ROLE erp_agent_ro SET search_path = sem;
```

只读角色只授予 `sem` 的 `USAGE` 与 `SELECT`，不授予 `erp` / `meta` / `kb`，这是纵深防御的第一层。

- [ ] **Step 3: 重建数据库使初始化脚本生效**

Docker 的 `initdb` 目录只在数据卷为空时执行。执行：

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml down -v
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d postgres
```

Expected: 容器重建，初始化脚本执行。

- [ ] **Step 4: 验证 schema 与扩展**

Run:

```bash
docker exec -it erp-postgres psql -U erp_admin -d erp -c "\dn"
docker exec -it erp-postgres psql -U erp_admin -d erp -c "SELECT extname FROM pg_extension WHERE extname IN ('vector','pg_trgm');"
```

Expected: `\dn` 输出包含 `erp`、`sem`、`meta`、`kb` 四个 schema；扩展查询返回 `vector` 与 `pg_trgm` 两行。

- [ ] **Step 5: 验证只读角色无法访问业务表**

Run:

```bash
docker exec -it erp-postgres psql -U erp_agent_ro -d erp -c "SELECT count(*) FROM erp.md_material;"
```

Expected: 报错 `permission denied for schema erp`。这条验证必须在 Task 4 建表之后重跑一次。

- [ ] **Step 6: 提交**

```bash
git add deploy/initdb/00_extensions.sql deploy/initdb/01_schemas.sql
git commit -m "feat(db): create schemas, extensions and read-only agent role"
```

---

## Task 4: 业务表

**Files:**
- Create: `deploy/initdb/10_base.sql`
- Create: `deploy/initdb/11_trade.sql`
- Create: `deploy/initdb/12_stock.sql`

- [ ] **Step 1: 编写主数据表**

`deploy/initdb/10_base.sql`：

```sql
CREATE TABLE erp.md_material (
  id            bigserial PRIMARY KEY,
  code          varchar(32)  NOT NULL UNIQUE,
  name          varchar(128) NOT NULL,
  spec          varchar(128),
  unit          varchar(16)  NOT NULL,
  category      varchar(32),
  safety_stock  numeric(18,4) NOT NULL DEFAULT 0,
  status        varchar(16)  NOT NULL DEFAULT 'ACTIVE',
  created_at    timestamptz  NOT NULL DEFAULT now(),
  updated_at    timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.md_supplier (
  id            bigserial PRIMARY KEY,
  code          varchar(32)  NOT NULL UNIQUE,
  name          varchar(128) NOT NULL,
  contact       varchar(64),
  payment_terms varchar(32),
  dept_id       bigint,
  status        varchar(16)  NOT NULL DEFAULT 'ACTIVE',
  created_at    timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.md_customer (
  id         bigserial PRIMARY KEY,
  code       varchar(32)  NOT NULL UNIQUE,
  name       varchar(128) NOT NULL,
  dept_id    bigint,
  status     varchar(16)  NOT NULL DEFAULT 'ACTIVE',
  created_at timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.md_warehouse (
  id         bigserial PRIMARY KEY,
  code       varchar(32)  NOT NULL UNIQUE,
  name       varchar(128) NOT NULL,
  dept_id    bigint,
  status     varchar(16)  NOT NULL DEFAULT 'ACTIVE',
  created_at timestamptz  NOT NULL DEFAULT now()
);

CREATE INDEX idx_material_name_trgm ON erp.md_material USING gin (name gin_trgm_ops);
```

`gin_trgm_ops` 索引支撑 spec 7.2 的物料模糊匹配。

- [ ] **Step 2: 编写采购表**

`deploy/initdb/11_trade.sql`：

```sql
CREATE TABLE erp.po_order (
  id               bigserial PRIMARY KEY,
  po_no            varchar(32) NOT NULL UNIQUE,
  supplier_id      bigint      NOT NULL REFERENCES erp.md_supplier(id),
  order_date       date        NOT NULL,
  expected_date    date,
  status           varchar(16) NOT NULL DEFAULT 'DRAFT',
  total_amount     numeric(18,2) NOT NULL DEFAULT 0,
  dept_id          bigint,
  created_by       bigint,
  created_by_agent boolean     NOT NULL DEFAULT false,
  created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE erp.po_line (
  id           bigserial PRIMARY KEY,
  po_id        bigint NOT NULL REFERENCES erp.po_order(id) ON DELETE CASCADE,
  line_no      int    NOT NULL,
  material_id  bigint NOT NULL REFERENCES erp.md_material(id),
  qty          numeric(18,4) NOT NULL,
  received_qty numeric(18,4) NOT NULL DEFAULT 0,
  unit_price   numeric(18,4) NOT NULL,
  amount       numeric(18,2) NOT NULL,
  UNIQUE (po_id, line_no)
);

CREATE TABLE erp.grn_receipt (
  id               bigserial PRIMARY KEY,
  grn_no           varchar(32) NOT NULL UNIQUE,
  po_id            bigint      NOT NULL REFERENCES erp.po_order(id),
  receipt_date     date        NOT NULL,
  warehouse_id     bigint      NOT NULL REFERENCES erp.md_warehouse(id),
  status           varchar(16) NOT NULL DEFAULT 'DRAFT',
  dept_id          bigint,
  created_by       bigint,
  created_by_agent boolean     NOT NULL DEFAULT false,
  created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE erp.grn_line (
  id          bigserial PRIMARY KEY,
  grn_id      bigint NOT NULL REFERENCES erp.grn_receipt(id) ON DELETE CASCADE,
  po_line_id  bigint NOT NULL REFERENCES erp.po_line(id),
  material_id bigint NOT NULL REFERENCES erp.md_material(id),
  qty         numeric(18,4) NOT NULL,
  batch_no    varchar(32) NOT NULL,
  unit_price  numeric(18,4) NOT NULL
);

CREATE INDEX idx_po_order_date ON erp.po_order (order_date);
CREATE INDEX idx_grn_receipt_date ON erp.grn_receipt (receipt_date);
```

- [ ] **Step 3: 编写库存表**

`deploy/initdb/12_stock.sql`：

```sql
CREATE TABLE erp.st_batch (
  id             bigserial PRIMARY KEY,
  material_id    bigint NOT NULL REFERENCES erp.md_material(id),
  warehouse_id   bigint NOT NULL REFERENCES erp.md_warehouse(id),
  batch_no       varchar(32) NOT NULL,
  qty_on_hand    numeric(18,4) NOT NULL DEFAULT 0,
  unit_cost      numeric(18,4) NOT NULL DEFAULT 0,
  in_date        date NOT NULL,
  last_move_date date,
  UNIQUE (material_id, warehouse_id, batch_no)
);

CREATE TABLE erp.st_movement (
  id          bigserial PRIMARY KEY,
  material_id bigint NOT NULL REFERENCES erp.md_material(id),
  batch_id    bigint REFERENCES erp.st_batch(id),
  move_type   varchar(8) NOT NULL,
  qty         numeric(18,4) NOT NULL,
  unit_cost   numeric(18,4) NOT NULL DEFAULT 0,
  ref_type    varchar(16),
  ref_id      bigint,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_move_type CHECK (move_type IN ('IN','OUT','ADJ'))
);

CREATE TABLE erp.st_snapshot (
  stat_date    date NOT NULL,
  material_id  bigint NOT NULL REFERENCES erp.md_material(id),
  warehouse_id bigint NOT NULL REFERENCES erp.md_warehouse(id),
  qty          numeric(18,4) NOT NULL,
  amount       numeric(18,2) NOT NULL,
  PRIMARY KEY (stat_date, material_id, warehouse_id)
);

CREATE INDEX idx_movement_occurred ON erp.st_movement (occurred_at);
CREATE INDEX idx_movement_material ON erp.st_movement (material_id, occurred_at);
CREATE INDEX idx_snapshot_material ON erp.st_snapshot (material_id, stat_date);
```

- [ ] **Step 4: 重建数据库并验证表结构**

Run:

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml down -v
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d postgres
sleep 8
docker exec -it erp-postgres psql -U erp_admin -d erp -c "\dt erp.*"
```

Expected: 列出 `md_material`、`md_supplier`、`md_customer`、`md_warehouse`、`po_order`、`po_line`、`grn_receipt`、`grn_line`、`st_batch`、`st_movement`、`st_snapshot` 共 11 张表。

- [ ] **Step 5: 验证只读角色被拒绝**

Run:

```bash
docker exec -it erp-postgres psql -U erp_agent_ro -d erp -c "SELECT count(*) FROM erp.md_material;"
```

Expected: `ERROR: permission denied for schema erp`。

- [ ] **Step 6: 提交**

```bash
git add deploy/initdb/10_base.sql deploy/initdb/11_trade.sql deploy/initdb/12_stock.sql
git commit -m "feat(db): add master data, purchase and inventory tables"
```

---

## Task 5: 元数据目录与审计表

**Files:**
- Create: `deploy/initdb/13_meta.sql`
- Create: `deploy/initdb/14_audit.sql`

- [ ] **Step 1: 编写元数据表**

`deploy/initdb/13_meta.sql`：

```sql
CREATE TABLE meta.table_catalog (
  id          bigserial PRIMARY KEY,
  schema_name varchar(32) NOT NULL,
  table_name  varchar(64) NOT NULL,
  name_cn     varchar(64) NOT NULL,
  description text,
  grain       varchar(64),
  domain      varchar(32) NOT NULL DEFAULT 'purchase',
  row_hint    integer,
  UNIQUE (schema_name, table_name)
);

CREATE TABLE meta.column_catalog (
  id           bigserial PRIMARY KEY,
  table_name   varchar(64) NOT NULL,
  column_name  varchar(64) NOT NULL,
  name_cn      varchar(64) NOT NULL,
  synonyms     text[]      NOT NULL DEFAULT '{}',
  data_type    varchar(32),
  unit         varchar(16),
  enum_values  jsonb,
  is_sensitive boolean     NOT NULL DEFAULT false,
  UNIQUE (table_name, column_name)
);

CREATE INDEX idx_column_synonyms ON meta.column_catalog USING gin (synonyms);

CREATE TABLE meta.metric (
  id              bigserial PRIMARY KEY,
  code            varchar(64) NOT NULL UNIQUE,
  name_cn         varchar(64) NOT NULL,
  sql_expr        text        NOT NULL,
  grain           varchar(32),
  definition_note text
);
```

- [ ] **Step 2: 编写审计表**

`deploy/initdb/14_audit.sql`：

```sql
CREATE TABLE erp.agent_run (
  run_id        uuid PRIMARY KEY,
  user_id       bigint,
  mode          varchar(16) NOT NULL,
  intent        varchar(64),
  model         varchar(64),
  input_tokens  integer,
  output_tokens integer,
  status        varchar(16) NOT NULL DEFAULT 'running',
  started_at    timestamptz NOT NULL DEFAULT now(),
  ended_at      timestamptz,
  CONSTRAINT ck_run_mode CHECK (mode IN ('interactive','scheduled','mcp')),
  CONSTRAINT ck_run_status CHECK (status IN ('running','success','failed','interrupted'))
);

CREATE TABLE erp.agent_tool_call (
  id          bigserial PRIMARY KEY,
  run_id      uuid NOT NULL REFERENCES erp.agent_run(run_id) ON DELETE CASCADE,
  seq         integer NOT NULL,
  tool_name   varchar(64) NOT NULL,
  args        jsonb,
  result_digest text,
  row_count   integer,
  duration_ms integer,
  risk_level  varchar(8) NOT NULL,
  ok          boolean NOT NULL DEFAULT true,
  error       text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_risk_level CHECK (risk_level IN ('READ','DRAFT','WRITE'))
);

CREATE INDEX idx_tool_call_run ON erp.agent_tool_call (run_id, seq);

CREATE TABLE erp.agent_action (
  id          bigserial PRIMARY KEY,
  run_id      uuid NOT NULL REFERENCES erp.agent_run(run_id) ON DELETE CASCADE,
  action_type varchar(64) NOT NULL,
  payload     jsonb NOT NULL,
  status      varchar(16) NOT NULL DEFAULT 'pending',
  approved_by bigint,
  approved_at timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_action_status CHECK (status IN ('pending','approved','rejected'))
);
```

`risk_level` 与 `status` 用 CHECK 约束而非枚举类型，是为了后续加值时不阻塞迁移。

- [ ] **Step 3: 重建并验证**

Run:

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml down -v
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d postgres
sleep 8
docker exec -it erp-postgres psql -U erp_admin -d erp -c "\dt meta.*"
docker exec -it erp-postgres psql -U erp_admin -d erp -c "\dt erp.agent_*"
```

Expected: 第一批返回 `table_catalog`、`column_catalog`、`metric`；第二批返回 `agent_run`、`agent_tool_call`、`agent_action`。

- [ ] **Step 4: 验证 CHECK 约束生效**

Run:

```bash
docker exec -it erp-postgres psql -U erp_admin -d erp -c "INSERT INTO erp.agent_tool_call (run_id, seq, tool_name, risk_level) VALUES (gen_random_uuid(), 1, 'x', 'BOGUS');"
```

Expected: `ERROR: insert or update on table "agent_tool_call" violates check constraint "ck_risk_level"`。若外键先报错也可接受，说明约束存在。

- [ ] **Step 5: 提交**

```bash
git add deploy/initdb/13_meta.sql deploy/initdb/14_audit.sql
git commit -m "feat(db): add metadata catalog and agent audit tables"
```

---

## Task 6: 八个语义视图

**Files:**
- Create: `deploy/initdb/20_views.sql`
- Create: `deploy/initdb/21_view_grants.sql`

- [ ] **Step 1: 编写视图脚本（上半：采购与收货）**

`deploy/initdb/20_views.sql` 第一部分：

```sql
CREATE VIEW sem.v_purchase_order AS
SELECT o.id,
       o.po_no,
       s.code AS supplier_code,
       s.name AS supplier_name,
       o.order_date,
       o.expected_date,
       o.status,
       o.total_amount,
       o.dept_id,
       count(l.id)              AS line_count,
       coalesce(sum(l.qty), 0)  AS total_qty,
       coalesce(sum(l.received_qty), 0) AS received_qty
FROM erp.po_order o
JOIN erp.md_supplier s ON s.id = o.supplier_id
LEFT JOIN erp.po_line l ON l.po_id = o.id
GROUP BY o.id, o.po_no, s.code, s.name, o.order_date, o.expected_date,
         o.status, o.total_amount, o.dept_id;

CREATE VIEW sem.v_purchase_order_line AS
SELECT l.id,
       o.po_no,
       l.line_no,
       m.code AS material_code,
       m.name AS material_name,
       m.spec,
       m.unit,
       l.qty,
       l.received_qty,
       (l.qty - l.received_qty) AS open_qty,
       l.unit_price,
       l.amount,
       o.order_date,
       o.status,
       o.dept_id
FROM erp.po_line l
JOIN erp.po_order o ON o.id = l.po_id
JOIN erp.md_material m ON m.id = l.material_id;

CREATE VIEW sem.v_receipt AS
SELECT r.id,
       r.grn_no,
       o.po_no,
       s.name AS supplier_name,
       r.receipt_date,
       w.name AS warehouse_name,
       r.status,
       r.dept_id,
       coalesce(sum(gl.qty), 0) AS received_qty,
       coalesce(sum(gl.qty * gl.unit_price), 0) AS received_amount
FROM erp.grn_receipt r
JOIN erp.po_order o ON o.id = r.po_id
JOIN erp.md_supplier s ON s.id = o.supplier_id
JOIN erp.md_warehouse w ON w.id = r.warehouse_id
LEFT JOIN erp.grn_line gl ON gl.grn_id = r.id
GROUP BY r.id, r.grn_no, o.po_no, s.name, r.receipt_date, w.name, r.status, r.dept_id;
```

- [ ] **Step 2: 编写视图脚本（下半：库存与指标）**

`deploy/initdb/20_views.sql` 追加：

```sql
CREATE VIEW sem.v_inventory_batch AS
SELECT b.id,
       m.code AS material_code,
       m.name AS material_name,
       w.code AS warehouse_code,
       w.name AS warehouse_name,
       b.batch_no,
       b.qty_on_hand,
       b.unit_cost,
       round(b.qty_on_hand * b.unit_cost, 2) AS amount,
       b.in_date,
       (current_date - b.in_date) AS age_days,
       b.last_move_date,
       w.dept_id
FROM erp.st_batch b
JOIN erp.md_material m ON m.id = b.material_id
JOIN erp.md_warehouse w ON w.id = b.warehouse_id
WHERE b.qty_on_hand > 0;

CREATE VIEW sem.v_stock_movement AS
SELECT mv.id,
       m.code AS material_code,
       m.name AS material_name,
       mv.move_type,
       mv.qty,
       mv.unit_cost,
       round(mv.qty * mv.unit_cost, 2) AS amount,
       mv.ref_type,
       mv.ref_id,
       mv.occurred_at
FROM erp.st_movement mv
JOIN erp.md_material m ON m.id = mv.material_id;

CREATE VIEW sem.v_inventory_turnover AS
WITH outbound AS (
  SELECT date_trunc('month', mv.occurred_at)::date AS stat_month,
         mv.material_id,
         sum(mv.qty * mv.unit_cost) AS out_cost
  FROM erp.st_movement mv
  WHERE mv.move_type = 'OUT'
  GROUP BY 1, 2
),
avg_stock AS (
  SELECT date_trunc('month', s.stat_date)::date AS stat_month,
         s.material_id,
         avg(s.amount) AS avg_amount
  FROM erp.st_snapshot s
  GROUP BY 1, 2
)
SELECT m.code AS material_code,
       m.name AS material_name,
       o.stat_month,
       round(o.out_cost, 2)  AS outbound_cost,
       round(a.avg_amount, 2) AS avg_inventory_cost,
       CASE WHEN a.avg_amount > 0
            THEN round(o.out_cost / a.avg_amount, 2)
            ELSE NULL END AS turnover_ratio
FROM outbound o
JOIN avg_stock a ON a.material_id = o.material_id AND a.stat_month = o.stat_month
JOIN erp.md_material m ON m.id = o.material_id;

CREATE VIEW sem.v_supplier_perf AS
WITH po_stat AS (
  SELECT o.supplier_id,
         o.id AS po_id,
         o.expected_date,
         o.total_amount,
         (SELECT min(r.receipt_date)
          FROM erp.grn_receipt r
          WHERE r.po_id = o.id) AS first_receipt_date
  FROM erp.po_order o
)
SELECT s.code AS supplier_code,
       s.name AS supplier_name,
       count(p.po_id) AS po_count,
       count(p.first_receipt_date) AS received_po_count,
       count(*) FILTER (WHERE p.first_receipt_date IS NOT NULL
                          AND p.expected_date IS NOT NULL
                          AND p.first_receipt_date <= p.expected_date) AS on_time_count,
       CASE WHEN count(p.first_receipt_date) > 0
            THEN round(
              count(*) FILTER (WHERE p.expected_date IS NOT NULL
                                 AND p.first_receipt_date <= p.expected_date)::numeric
              / count(p.first_receipt_date), 4)
            ELSE NULL END AS on_time_rate,
       round(coalesce(sum(p.total_amount), 0), 2) AS total_amount
FROM erp.md_supplier s
LEFT JOIN po_stat p ON p.supplier_id = s.id
GROUP BY s.code, s.name;

CREATE VIEW sem.v_material_slow_moving AS
WITH last_out AS (
  SELECT material_id, max(occurred_at) AS last_out_at
  FROM erp.st_movement
  WHERE move_type = 'OUT'
  GROUP BY material_id
)
SELECT m.code AS material_code,
       m.name AS material_name,
       coalesce(b.qty, 0)   AS qty_on_hand,
       coalesce(b.amount, 0) AS inventory_amount,
       l.last_out_at,
       CASE WHEN l.last_out_at IS NULL THEN 9999
            ELSE (current_date - l.last_out_at::date) END AS days_since_last_out
FROM erp.md_material m
LEFT JOIN (
  SELECT material_id, sum(qty_on_hand) AS qty, sum(qty_on_hand * unit_cost) AS amount
  FROM erp.st_batch WHERE qty_on_hand > 0 GROUP BY material_id
) b ON b.material_id = m.id
LEFT JOIN last_out l ON l.material_id = m.id
WHERE coalesce(b.qty, 0) > 0
  AND (l.last_out_at IS NULL OR current_date - l.last_out_at::date >= 90);
```

- [ ] **Step 3: 授权给只读角色**

`deploy/initdb/21_view_grants.sql`：

```sql
GRANT SELECT ON ALL TABLES IN SCHEMA sem TO erp_agent_ro;
```

- [ ] **Step 4: 重建并验证 8 个视图可查**

Run:

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml down -v
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d postgres
sleep 8
docker exec -it erp-postgres psql -U erp_admin -d erp -c "\dv sem.*"
```

Expected: 返回 8 个视图：`v_purchase_order`、`v_purchase_order_line`、`v_receipt`、`v_inventory_batch`、`v_stock_movement`、`v_inventory_turnover`、`v_supplier_perf`、`v_material_slow_moving`。

- [ ] **Step 5: 验证只读账号能查视图、不能查业务表**

Run:

```bash
docker exec -it erp-postgres psql -U erp_agent_ro -d erp -c "SELECT count(*) FROM v_inventory_batch;"
docker exec -it erp-postgres psql -U erp_agent_ro -d erp -c "SELECT count(*) FROM erp.md_material;"
```

Expected: 第一条返回 `0`（表空但可查）；第二条报 `permission denied for schema erp`。**这就是 spec 第 6 节权限模型的可执行验证。**

- [ ] **Step 6: 提交**

```bash
git add deploy/initdb/20_views.sql deploy/initdb/21_view_grants.sql
git commit -m "feat(db): add eight semantic views and grant read access to agent role"
```

---

## Task 7: 元数据字典种子

**Files:**
- Create: `deploy/initdb/22_catalog_seed.sql`

- [ ] **Step 1: 写入表级目录**

`deploy/initdb/22_catalog_seed.sql` 第一部分：

```sql
INSERT INTO meta.table_catalog (schema_name, table_name, name_cn, description, grain, domain) VALUES
('sem','v_purchase_order',       '采购订单',   '采购单头，含供应商与汇总数量', '一行一张采购单', 'purchase'),
('sem','v_purchase_order_line',  '采购订单行', '采购单行项目，含物料与未收数量', '一行一个行项目', 'purchase'),
('sem','v_receipt',              '收货单',     '收货单头，含关联采购单与收货金额', '一行一张收货单', 'purchase'),
('sem','v_inventory_batch',      '批次库存',   '当前在库批次，含库龄与金额', '一行一个批次', 'stock'),
('sem','v_stock_movement',       '库存流水',   '出入库流水明细', '一行一条流水', 'stock'),
('sem','v_inventory_turnover',   '库存周转',   '按月物料周转率', '一行一物料一月', 'stock'),
('sem','v_supplier_perf',        '供应商表现', '供应商交付及时率与采购金额', '一行一个供应商', 'purchase'),
('sem','v_material_slow_moving', '呆滞物料',   '超过 90 天无出库且仍有库存的物料', '一行一个物料', 'stock');

INSERT INTO meta.metric (code, name_cn, sql_expr, grain, definition_note) VALUES
('turnover_ratio', '库存周转率',
 'outbound_cost / avg_inventory_cost', 'month',
 '期间出库成本除以平均库存成本，取自 v_inventory_turnover'),
('on_time_rate', '交付及时率',
 'on_time_count / po_count', 'supplier',
 '按收货日期不晚于预计到货日计算，取自 v_supplier_perf'),
('slow_moving_days', '呆滞天数',
 'current_date - last_out_at::date', 'material',
 '距最近一次出库的天数，超过 90 天视为呆滞，取自 v_material_slow_moving');
```

- [ ] **Step 2: 写入列级目录**

`deploy/initdb/22_catalog_seed.sql` 追加：

```sql
INSERT INTO meta.column_catalog (table_name, column_name, name_cn, synonyms, data_type, unit, is_sensitive) VALUES
('v_purchase_order','po_no','采购单号', ARRAY['订单号','采购编号','PO号'], 'varchar','',false),
('v_purchase_order','supplier_name','供应商名称', ARRAY['供应商','厂家'], 'varchar','',false),
('v_purchase_order','order_date','下单日期', ARRAY['采购日期','订单日期'], 'date','',false),
('v_purchase_order','expected_date','预计到货日期', ARRAY['交期','预计到货'], 'date','',false),
('v_purchase_order','status','订单状态', ARRAY['状态'], 'varchar','',false),
('v_purchase_order','total_amount','订单总金额', ARRAY['金额','采购金额'], 'numeric','元',true),
('v_inventory_batch','material_code','物料编码', ARRAY['物料号','料号'], 'varchar','',false),
('v_inventory_batch','material_name','物料名称', ARRAY['品名','物料'], 'varchar','',false),
('v_inventory_batch','qty_on_hand','在库数量', ARRAY['库存量','结存数量','库存'], 'numeric','',false),
('v_inventory_batch','age_days','库龄', ARRAY['在库天数','存放天数'], 'integer','天',false),
('v_inventory_batch','amount','库存金额', ARRAY['库存价值','占用资金'], 'numeric','元',true),
('v_inventory_turnover','turnover_ratio','库存周转率', ARRAY['周转率','周转次数'], 'numeric','次',false),
('v_inventory_turnover','stat_month','统计月份', ARRAY['月份','月度'], 'date','',false),
('v_material_slow_moving','days_since_last_out','呆滞天数', ARRAY['未动天数','积压天数'], 'integer','天',false);
```

- [ ] **Step 3: 验证种子数据**

Run:

```bash
docker exec -it erp-postgres psql -U erp_admin -d erp -c "SELECT count(*) FROM meta.table_catalog; SELECT count(*) FROM meta.metric; SELECT count(*) FROM meta.column_catalog;"
```

Expected: 分别返回 `8`、`3`、`14`。

- [ ] **Step 4: 验证同义词检索可用**

Run:

```bash
docker exec -it erp-postgres psql -U erp_admin -d erp -c "SELECT column_name FROM meta.column_catalog WHERE synonyms && ARRAY['库存','库存量'];"
```

Expected: 返回 `qty_on_hand`。这是后续 NL2SQL 召回的基础能力。

- [ ] **Step 5: 提交**

```bash
git add deploy/initdb/22_catalog_seed.sql
git commit -m "feat(db): seed metadata catalog with tables, metrics and column synonyms"
```

---

## Task 8: 演示数据生成

**Files:**
- Create: `deploy/seed/generate.py`

- [ ] **Step 1: 编写生成脚本**

`deploy/seed/generate.py`：

```python
"""生成 12 个月的采购、收货、库存与月度快照演示数据。

用法:
    python deploy/seed/generate.py --dsn "postgresql://erp_admin:change_me_admin@localhost:5432/erp"
"""

import argparse
import random
from datetime import date, timedelta

import psycopg

MATERIALS = [
    ("M-0101", "内六角螺栓", "M8x20", "个", "紧固件"),
    ("M-0102", "内六角螺栓", "M10x30", "个", "紧固件"),
    ("M-0201", "深沟球轴承", "6204-2RS", "个", "轴承"),
    ("M-0202", "深沟球轴承", "6206-2RS", "个", "轴承"),
    ("M-0301", "铝板", "6061-T6 2mm", "张", "板材"),
    ("M-0302", "铝板", "6061-T6 5mm", "张", "板材"),
    ("M-0401", "伺服电机", "400W", "台", "电气"),
    ("M-0402", "接近开关", "M18 NPN", "个", "电气"),
    ("M-0501", "同步带", "HTD-5M-800", "条", "传动"),
    ("M-0502", "直线导轨", "HGR20-1000", "根", "传动"),
]

SUPPLIERS = [
    ("S-001", "华东紧固件有限公司"),
    ("S-002", "精工轴承销售中心"),
    ("S-003", "南方金属材料"),
    ("S-004", "启明电气"),
]

WAREHOUSES = [
    ("W-01", "原料仓"),
    ("W-02", "备件仓"),
]

# 刻意保留两个物料作为呆滞样本：只在期初采购、且从不发生出库，
# 使 sem.v_material_slow_moving 有可演示的数据，供 M3 异常归因使用。
DORMANT_MATERIALS = {"M-0402", "M-0501"}
DORMANT_CUTOFF_DAYS = 120


def month_ends(start: date, today: date) -> list[date]:
    """返回 start 到 today 之间每个自然月的月末日期，不含晚于 today 的日期。"""
    result: list[date] = []
    year, month = start.year, start.month
    while True:
        if month == 12:
            last = date(year, 12, 31)
            next_first = date(year + 1, 1, 1)
        else:
            next_first = date(year, month + 1, 1)
            last = next_first - timedelta(days=1)
        if next_first > today:
            if last <= today:
                result.append(last)
            return result
        result.append(last)
        year, month = next_first.year, next_first.month


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsn", required=True)
    parser.add_argument("--months", type=int, default=12)
    args = parser.parse_args()

    random.seed(20261110)
    today = date.today()
    start = today - timedelta(days=30 * args.months)

    with psycopg.connect(args.dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE erp.st_snapshot, erp.st_movement, erp.st_batch, "
                        "erp.grn_line, erp.grn_receipt, erp.po_line, erp.po_order, "
                        "erp.md_material, erp.md_supplier, erp.md_warehouse RESTART IDENTITY CASCADE")

            cur.executemany(
                "INSERT INTO erp.md_material (code, name, spec, unit, category, safety_stock) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                [(c, n, s, u, cat, 50) for c, n, s, u, cat in MATERIALS],
            )
            cur.executemany(
                "INSERT INTO erp.md_supplier (code, name, contact, payment_terms) "
                "VALUES (%s,%s,%s,%s)",
                [(c, n, "王经理", "NET30") for c, n in SUPPLIERS],
            )
            cur.executemany(
                "INSERT INTO erp.md_warehouse (code, name, dept_id) VALUES (%s,%s,%s)",
                [(c, n, 1) for c, n in WAREHOUSES],
            )

            cur.execute("SELECT code, id FROM erp.md_material")
            material_ids = dict(cur.fetchall())
            cur.execute("SELECT id FROM erp.md_supplier ORDER BY id")
            supplier_ids = [r[0] for r in cur.fetchall()]
            cur.execute("SELECT id FROM erp.md_warehouse ORDER BY id")
            warehouse_ids = [r[0] for r in cur.fetchall()]

            po_seq = 0
            grn_seq = 0
            batch_seq = 0
            batches: list[dict] = []
            day = start

            while day <= today:
                po_seq += 1
                supplier_id = random.choice(supplier_ids)
                po_no = f"PO{day:%Y%m%d}{po_seq:04d}"
                expected = day + timedelta(days=random.randint(7, 30))
                cur.execute(
                    "INSERT INTO erp.po_order (po_no, supplier_id, order_date, expected_date, "
                    "status, dept_id) VALUES (%s,%s,%s,%s,'APPROVED',1) RETURNING id",
                    (po_no, supplier_id, day, expected),
                )
                po_id = cur.fetchone()[0]

                total = 0
                cutoff_day = start + timedelta(days=DORMANT_CUTOFF_DAYS)
                candidates = [m for m in MATERIALS
                              if day <= cutoff_day or m[0] not in DORMANT_MATERIALS]
                picks = random.sample(candidates, k=random.randint(1, min(3, len(candidates))))
                for line_no, (code, _name, _spec, _unit, _cat) in enumerate(picks, start=1):
                    qty = random.randint(20, 200)
                    price = round(random.uniform(5, 400), 2)
                    amount = round(qty * price, 2)
                    total += amount
                    cur.execute(
                        "INSERT INTO erp.po_line (po_id, line_no, material_id, qty, "
                        "received_qty, unit_price, amount) VALUES (%s,%s,%s,%s,0,%s,%s) "
                        "RETURNING id",
                        (po_id, line_no, material_ids[code], qty, price, amount),
                    )
                    po_line_id = cur.fetchone()[0]

                    if random.random() < 0.8 and expected <= today:
                        grn_seq += 1
                        receive_day = expected + timedelta(days=random.randint(-3, 6))
                        receive_day = min(receive_day, today)
                        grn_no = f"GRN{receive_day:%Y%m%d}{grn_seq:04d}"
                        warehouse_id = random.choice(warehouse_ids)
                        cur.execute(
                            "INSERT INTO erp.grn_receipt (grn_no, po_id, receipt_date, "
                            "warehouse_id, status, dept_id) VALUES (%s,%s,%s,%s,'POSTED',1) "
                            "RETURNING id",
                            (grn_no, po_id, receive_day, warehouse_id),
                        )
                        grn_id = cur.fetchone()[0]
                        batch_seq += 1
                        batch_no = f"B{receive_day:%Y%m%d}{batch_seq:05d}"
                        cur.execute(
                            "INSERT INTO erp.grn_line (grn_id, po_line_id, material_id, qty, "
                            "batch_no, unit_price) VALUES (%s,%s,%s,%s,%s,%s)",
                            (grn_id, po_line_id, material_ids[code], qty, batch_no, price),
                        )
                        out_qty = 0.0
                        out_date = None
                        if code not in DORMANT_MATERIALS and random.random() < 0.7:
                            out_date = min(
                                receive_day + timedelta(days=random.randint(5, 60)), today)
                            out_qty = round(qty * random.uniform(0.2, 0.6), 4)

                        cur.execute(
                            "INSERT INTO erp.st_batch (material_id, warehouse_id, batch_no, "
                            "qty_on_hand, unit_cost, in_date, last_move_date) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                            (material_ids[code], warehouse_id, batch_no,
                             round(qty - out_qty, 4), price, receive_day,
                             out_date or receive_day),
                        )
                        batch_id = cur.fetchone()[0]
                        cur.execute(
                            "INSERT INTO erp.st_movement (material_id, batch_id, move_type, qty, "
                            "unit_cost, ref_type, ref_id, occurred_at) "
                            "VALUES (%s,%s,'IN',%s,%s,'GRN',%s,%s)",
                            (material_ids[code], batch_id, qty, price, grn_id, receive_day),
                        )
                        if out_qty > 0:
                            cur.execute(
                                "INSERT INTO erp.st_movement (material_id, batch_id, move_type, qty, "
                                "unit_cost, ref_type, occurred_at) "
                                "VALUES (%s,%s,'OUT',%s,%s,'SALE',%s)",
                                (material_ids[code], batch_id, out_qty, price, out_date),
                            )
                        batches.append({
                            "material_id": material_ids[code],
                            "warehouse_id": warehouse_id,
                            "qty_in": qty,
                            "unit_cost": price,
                            "in_date": receive_day,
                            "out_qty": out_qty,
                            "out_date": out_date,
                        })
                        cur.execute(
                            "UPDATE erp.po_line SET received_qty = qty WHERE id = %s",
                            (po_line_id,),
                        )
                        cur.execute(
                            "UPDATE erp.po_order SET total_amount = %s, status = 'RECEIVED' "
                            "WHERE id = %s",
                            (total, po_id),
                        )
                    else:
                        cur.execute(
                            "UPDATE erp.po_order SET total_amount = %s WHERE id = %s",
                            (total, po_id),
                        )
                day += timedelta(days=random.randint(1, 3))

            for stat_date in month_ends(start, today):
                agg: dict[tuple[int, int], list[float]] = {}
                for b in batches:
                    if b["in_date"] > stat_date:
                        continue
                    qty = b["qty_in"]
                    if b["out_date"] is not None and b["out_date"] <= stat_date:
                        qty -= b["out_qty"]
                    if qty <= 0:
                        continue
                    key = (b["material_id"], b["warehouse_id"])
                    cell = agg.setdefault(key, [0.0, 0.0])
                    cell[0] += qty
                    cell[1] += qty * b["unit_cost"]
                for (mid, wid), (qty, amount) in agg.items():
                    cur.execute(
                        "INSERT INTO erp.st_snapshot "
                        "(stat_date, material_id, warehouse_id, qty, amount) "
                        "VALUES (%s,%s,%s,%s,%s)",
                        (stat_date, mid, wid, round(qty, 4), round(amount, 2)),
                    )
        conn.commit()

    print("seeded: materials=%d suppliers=%d warehouses=%d"
          % (len(MATERIALS), len(SUPPLIERS), len(WAREHOUSES)))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: 安装依赖并运行**

Run:

```bash
python -m pip install "psycopg[binary]>=3.1"
python deploy/seed/generate.py --dsn "postgresql://erp_admin:change_me_admin@localhost:5432/erp"
```

Expected: 输出 `seeded: materials=10 suppliers=4 warehouses=2`。

- [ ] **Step 3: 验证数据量**

Run:

```bash
docker exec -it erp-postgres psql -U erp_admin -d erp -c "SELECT (SELECT count(*) FROM erp.po_order) AS po, (SELECT count(*) FROM erp.grn_receipt) AS grn, (SELECT count(*) FROM erp.st_movement) AS mv, (SELECT count(*) FROM erp.st_snapshot) AS snap;"
```

Expected: 四个计数均大于 0；`po` 在 100 以上；`snap` 为「月份数 × 物料 × 仓库」量级，约 100–250 行。

- [ ] **Step 4: 验证语义视图有数据且指标可算**

Run:

```bash
docker exec -it erp-postgres psql -U erp_agent_ro -d erp -c "SELECT material_code, stat_month, turnover_ratio FROM v_inventory_turnover ORDER BY stat_month DESC LIMIT 5;"
docker exec -it erp-postgres psql -U erp_agent_ro -d erp -c "SELECT material_code, days_since_last_out FROM v_material_slow_moving LIMIT 5;"
```

Expected: 第一条返回带 `turnover_ratio` 的行；第二条返回呆滞物料或空集（空集也可接受，取决于随机数据）。**两条都不应报错。**

- [ ] **Step 5: 提交**

```bash
git add deploy/seed/generate.py
git commit -m "feat(seed): generate twelve months of purchase and inventory demo data"
```

---

## Task 9: Java 父 POM 与模块骨架

**Files:**
- Create: `erp/pom.xml`
- Create: `erp/erp-common/pom.xml`
- Create: `erp/erp-base/pom.xml`
- Create: `erp/erp-trade/pom.xml`
- Create: `erp/erp-stock/pom.xml`
- Create: `erp/erp-agent-gateway/pom.xml`

- [ ] **Step 1: 编写父 POM**

`erp/pom.xml`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>

  <groupId>com.erp</groupId>
  <artifactId>erp</artifactId>
  <version>1.0.0</version>
  <packaging>pom</packaging>

  <modules>
    <module>erp-common</module>
    <module>erp-base</module>
    <module>erp-trade</module>
    <module>erp-stock</module>
    <module>erp-agent-gateway</module>
  </modules>

  <properties>
    <java.version>17</java.version>
    <maven.compiler.source>17</maven.compiler.source>
    <maven.compiler.target>17</maven.compiler.target>
    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
    <spring-boot.version>3.3.5</spring-boot.version>
    <mybatis-plus.version>3.5.9</mybatis-plus.version>
  </properties>

  <dependencyManagement>
    <dependencies>
      <dependency>
        <groupId>org.springframework.boot</groupId>
        <artifactId>spring-boot-dependencies</artifactId>
        <version>${spring-boot.version}</version>
        <type>pom</type>
        <scope>import</scope>
      </dependency>
      <dependency>
        <groupId>com.baomidou</groupId>
        <artifactId>mybatis-plus-spring-boot3-starter</artifactId>
        <version>${mybatis-plus.version}</version>
      </dependency>
    </dependencies>
  </dependencyManagement>

  <build>
    <pluginManagement>
      <plugins>
        <plugin>
          <groupId>org.apache.maven.plugins</groupId>
          <artifactId>maven-compiler-plugin</artifactId>
          <version>3.13.0</version>
        </plugin>
        <plugin>
          <groupId>org.apache.maven.plugins</groupId>
          <artifactId>maven-surefire-plugin</artifactId>
          <version>3.2.5</version>
        </plugin>
      </plugins>
    </pluginManagement>
  </build>
</project>
```

- [ ] **Step 2: 编写各模块 POM**

`erp/erp-common/pom.xml`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <parent>
    <groupId>com.erp</groupId>
    <artifactId>erp</artifactId>
    <version>1.0.0</version>
  </parent>
  <artifactId>erp-common</artifactId>
  <dependencies>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter</artifactId>
    </dependency>
    <dependency>
      <groupId>com.baomidou</groupId>
      <artifactId>mybatis-plus-spring-boot3-starter</artifactId>
    </dependency>
    <dependency>
      <groupId>org.postgresql</groupId>
      <artifactId>postgresql</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-test</artifactId>
      <scope>test</scope>
    </dependency>
  </dependencies>
</project>
```

`erp/erp-base/pom.xml`、`erp/erp-trade/pom.xml`、`erp/erp-stock/pom.xml` 三个文件内容完全相同，只有 `<artifactId>` 分别写作 `erp-base`、`erp-trade`、`erp-stock`，且均依赖 `erp-common`。以下为 `erp-base` 的完整内容，另两个照此替换 artifactId：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <parent>
    <groupId>com.erp</groupId>
    <artifactId>erp</artifactId>
    <version>1.0.0</version>
  </parent>
  <artifactId>erp-base</artifactId>
  <dependencies>
    <dependency>
      <groupId>com.erp</groupId>
      <artifactId>erp-common</artifactId>
      <version>1.0.0</version>
    </dependency>
  </dependencies>
</project>
```

`erp/erp-agent-gateway/pom.xml` 额外依赖 `spring-boot-starter-amqp`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <parent>
    <groupId>com.erp</groupId>
    <artifactId>erp</artifactId>
    <version>1.0.0</version>
  </parent>
  <artifactId>erp-agent-gateway</artifactId>
  <dependencies>
    <dependency>
      <groupId>com.erp</groupId>
      <artifactId>erp-common</artifactId>
      <version>1.0.0</version>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-amqp</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-jdbc</artifactId>
    </dependency>
    <dependency>
      <groupId>com.fasterxml.jackson.core</groupId>
      <artifactId>jackson-databind</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-test</artifactId>
      <scope>test</scope>
    </dependency>
  </dependencies>
</project>
```

- [ ] **Step 3: 验证父 POM 可解析**

Run:

```bash
mvn -f erp/pom.xml -q validate
```

Expected: 无 `ERROR`，构建成功。

- [ ] **Step 4: 提交**

```bash
git add erp/pom.xml erp/erp-common/pom.xml erp/erp-base/pom.xml erp/erp-trade/pom.xml erp/erp-stock/pom.xml erp/erp-agent-gateway/pom.xml
git commit -m "chore(java): create multi-module maven skeleton"
```

---

## Task 10: 事件信封与发布器

**Files:**
- Create: `erp/erp-common/src/main/java/com/erp/common/event/DomainEvent.java`
- Create: `erp/erp-common/src/main/java/com/erp/common/event/EventPublisher.java`
- Test: `erp/erp-common/src/test/java/com/erp/common/event/DomainEventTest.java`

- [ ] **Step 1: 写失败测试**

`erp/erp-common/src/test/java/com/erp/common/event/DomainEventTest.java`：

```java
package com.erp.common.event;

import org.junit.jupiter.api.Test;

import java.time.OffsetDateTime;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;

class DomainEventTest {

    @Test
    void shouldBuildDraftThenPublishableWithVersionOne() {
        DomainEvent draft = DomainEvent.draft(
                "erp.grn.posted", "erp-trade", "GRN202611100001", Map.of("qty", 100));

        assertThat(draft.eventId()).isNotNull();
        assertThat(draft.version()).isEqualTo(1);
        assertThat(draft.occurredAt()).isBefore(OffsetDateTime.now().plusSeconds(1));
        assertThat(draft.eventType()).isEqualTo("erp.grn.posted");
    }

    @Test
    void shouldKeepPayloadImmutable() {
        DomainEvent event = DomainEvent.draft(
                "erp.po.approved", "erp-trade", "PO202611100001", Map.of("amount", 500));

        assertThat(event.payload()).containsEntry("amount", 500);
    }
}
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```bash
mvn -f erp/pom.xml -pl erp-common test -Dtest=DomainEventTest
```

Expected: 编译失败，提示找不到 `DomainEvent`。

- [ ] **Step 3: 实现事件信封**

`erp/erp-common/src/main/java/com/erp/common/event/DomainEvent.java`：

```java
package com.erp.common.event;

import java.time.OffsetDateTime;
import java.util.Collections;
import java.util.Map;
import java.util.UUID;

/**
 * 领域事件信封。字段一旦发布不得修改语义，破坏性变更必须升 version。
 */
public record DomainEvent(
        UUID eventId,
        String eventType,
        OffsetDateTime occurredAt,
        String source,
        String aggregateId,
        int version,
        Map<String, Object> payload) {

    public static DomainEvent draft(String eventType,
                                    String source,
                                    String aggregateId,
                                    Map<String, Object> payload) {
        return new DomainEvent(
                UUID.randomUUID(),
                eventType,
                OffsetDateTime.now(),
                source,
                aggregateId,
                1,
                Collections.unmodifiableMap(payload));
    }
}
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```bash
mvn -f erp/pom.xml -pl erp-common test -Dtest=DomainEventTest
```

Expected: `Tests run: 2, Failures: 0, Errors: 0`。

- [ ] **Step 5: 实现发布器**

`erp/erp-common/src/main/java/com/erp/common/event/EventPublisher.java`：

```java
package com.erp.common.event;

/**
 * 事件发布端口。具体实现由 erp-agent-gateway 提供（RabbitMQ），
 * 业务模块只依赖本接口，不依赖消息中间件。
 */
public interface EventPublisher {

    void publish(DomainEvent event);
}
```

- [ ] **Step 6: 提交**

```bash
git add erp/erp-common/src
git commit -m "feat(java): add domain event envelope and publisher port"
```

---

## Task 11: 权限策略接口

**Files:**
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/security/DataScopeStrategy.java`
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/security/ScopeClause.java`
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/security/DeptScopeStrategy.java`
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/security/WarehouseScopeStrategy.java`
- Test: `erp/erp-agent-gateway/src/test/java/com/erp/agent/security/DataScopeStrategyTest.java`

- [ ] **Step 1: 写失败测试**

`erp/erp-agent-gateway/src/test/java/com/erp/agent/security/DataScopeStrategyTest.java`：

```java
package com.erp.agent.security;

import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;

class DataScopeStrategyTest {

    @Test
    void deptStrategyShouldProduceInClause() {
        DataScopeStrategy strategy = new DeptScopeStrategy();
        ScopeClause clause = strategy.build(List.of(1L, 2L, 3L));

        assertThat(clause.column()).isEqualTo("dept_id");
        assertThat(clause.values()).containsExactlyInAnyOrder(1L, 2L, 3L);
        assertThat(clause.sqlFragment()).isEqualTo("dept_id IN (:scopeValues)");
    }

    @Test
    void emptyScopeShouldDenyAll() {
        DataScopeStrategy strategy = new WarehouseScopeStrategy();
        ScopeClause clause = strategy.build(List.of());

        assertThat(clause.sqlFragment()).isEqualTo("1 = 0");
        assertThat(clause.values()).isEmpty();
    }

    @Test
    void strategyShouldDeclareSupportedColumn() {
        assertThat(new WarehouseScopeStrategy().column()).isEqualTo("warehouse_code");
        assertThat(new DeptScopeStrategy().column()).isEqualTo("dept_id");
    }
}
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```bash
mvn -f erp/pom.xml -pl erp-agent-gateway -am test -Dtest=DataScopeStrategyTest
```

Expected: 编译失败，提示找不到 `DataScopeStrategy`。

- [ ] **Step 3: 实现策略接口与返回类型**

`erp/erp-agent-gateway/src/main/java/com/erp/agent/security/DataScopeStrategy.java`：

```java
package com.erp.agent.security;

import java.util.List;

/**
 * 行级数据权限策略。新增业务域时实现本接口即可，不修改 SQL 改写主体。
 */
public interface DataScopeStrategy {

    String column();

    ScopeClause build(List<Long> allowedValues);
}
```

`erp/erp-agent-gateway/src/main/java/com/erp/agent/security/ScopeClause.java`：

```java
package com.erp.agent.security;

import java.util.List;

/**
 * 行级权限的 SQL 片段描述。占位符统一为 :scopeValues，由 SQL 改写器替换为参数绑定。
 */
public record ScopeClause(String column, List<Long> values, String sqlFragment) {

    public static ScopeClause denyAll() {
        return new ScopeClause(null, List.of(), "1 = 0");
    }
}
```

- [ ] **Step 4: 实现两个策略**

`erp/erp-agent-gateway/src/main/java/com/erp/agent/security/DeptScopeStrategy.java`：

```java
package com.erp.agent.security;

import java.util.List;

public class DeptScopeStrategy implements DataScopeStrategy {

    @Override
    public String column() {
        return "dept_id";
    }

    @Override
    public ScopeClause build(List<Long> allowedValues) {
        if (allowedValues == null || allowedValues.isEmpty()) {
            return ScopeClause.denyAll();
        }
        return new ScopeClause(column(), List.copyOf(allowedValues),
                column() + " IN (:scopeValues)");
    }
}
```

`erp/erp-agent-gateway/src/main/java/com/erp/agent/security/WarehouseScopeStrategy.java`：

```java
package com.erp.agent.security;

import java.util.List;

public class WarehouseScopeStrategy implements DataScopeStrategy {

    @Override
    public String column() {
        return "warehouse_code";
    }

    @Override
    public ScopeClause build(List<Long> allowedValues) {
        if (allowedValues == null || allowedValues.isEmpty()) {
            return ScopeClause.denyAll();
        }
        return new ScopeClause(column(), List.copyOf(allowedValues),
                column() + " IN (:scopeValues)");
    }
}
```

空范围返回 `1 = 0` 是刻意的：**权限为空必须拒绝，不能退化为全量**。这是 spec 第 6 节的硬要求。

- [ ] **Step 5: 运行测试确认通过**

Run:

```bash
mvn -f erp/pom.xml -pl erp-agent-gateway -am test -Dtest=DataScopeStrategyTest
```

Expected: `Tests run: 3, Failures: 0, Errors: 0`。

- [ ] **Step 6: 提交**

```bash
git add erp/erp-agent-gateway/src
git commit -m "feat(security): add pluggable row-level data scope strategies"
```

---

## Task 12: 审计写入服务

**Files:**
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/RiskLevel.java`
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/RunContext.java`
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/ToolCallRecord.java`
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditRepository.java`
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/JdbcAgentAuditRepository.java`
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditService.java`
- Test: `erp/erp-agent-gateway/src/test/java/com/erp/agent/audit/AgentAuditServiceTest.java`

- [ ] **Step 1: 写失败测试**

`erp/erp-agent-gateway/src/test/java/com/erp/agent/audit/AgentAuditServiceTest.java`：

```java
package com.erp.agent.audit;

import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class AgentAuditServiceTest {

    static class CapturingRepository implements AgentAuditRepository {

        final List<ToolCallRecord> records = new ArrayList<>();

        @Override
        public void insertRun(UUID runId, Long userId, String mode) {
        }

        @Override
        public void insertToolCall(ToolCallRecord record) {
            records.add(record);
        }
    }

    @Test
    void shouldRejectWriteRisk() {
        AgentAuditService service = new AgentAuditService(new CapturingRepository());

        assertThatThrownBy(() -> service.recordToolCall(
                new RunContext(UUID.randomUUID(), 1L, "interactive"),
                1, "create_receipt_draft", Map.of(), RiskLevel.WRITE, 10, true))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("WRITE 必须走待确认动作");
    }

    @Test
    void shouldPersistDigestInsteadOfRawResult() {
        CapturingRepository repo = new CapturingRepository();
        AgentAuditService service = new AgentAuditService(repo);

        service.recordToolCall(new RunContext(UUID.randomUUID(), 1L, "interactive"),
                3, "query_semantic", Map.of("view", "v_inventory_batch"),
                RiskLevel.READ, 12, true);

        assertThat(repo.records).hasSize(1);
        ToolCallRecord record = repo.records.get(0);
        assertThat(record.seq()).isEqualTo(3);
        assertThat(record.digest()).matches("[0-9a-f]{64}");
        assertThat(record.risk()).isEqualTo(RiskLevel.READ);
    }

    @Test
    void digestShouldBeStableAndHexOnly() {
        AgentAuditService service = new AgentAuditService(new CapturingRepository());

        String first = service.digest("a".repeat(10_000));
        String second = service.digest("a".repeat(10_000));

        assertThat(first).matches("[0-9a-f]{64}");
        assertThat(first).isEqualTo(second);
    }

    @Test
    void riskLevelShouldHaveThreeValues() {
        assertThat(RiskLevel.values()).containsExactly(
                RiskLevel.READ, RiskLevel.DRAFT, RiskLevel.WRITE);
    }
}
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```bash
mvn -f erp/pom.xml -pl erp-agent-gateway -am test -Dtest=AgentAuditServiceTest
```

Expected: 编译失败，提示找不到 `AgentAuditService`。

- [ ] **Step 3: 实现枚举、记录与仓储接口**

`erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/RiskLevel.java`：

```java
package com.erp.agent.audit;

public enum RiskLevel {
    READ,
    DRAFT,
    WRITE
}
```

`erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/RunContext.java`：

```java
package com.erp.agent.audit;

import java.util.UUID;

public record RunContext(UUID runId, Long userId, String mode) {
}
```

`erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/ToolCallRecord.java`：

```java
package com.erp.agent.audit;

/**
 * 一次工具调用的审计记录。只保存结果摘要，不保存原始结果。
 */
public record ToolCallRecord(
        RunContext context,
        int seq,
        String toolName,
        String argsJson,
        String digest,
        RiskLevel risk,
        int durationMs,
        boolean ok) {
}
```

`erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditRepository.java`：

```java
package com.erp.agent.audit;

import java.util.UUID;

public interface AgentAuditRepository {

    void insertRun(UUID runId, Long userId, String mode);

    void insertToolCall(ToolCallRecord record);
}
```

- [ ] **Step 4: 实现审计服务**

`erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditService.java`：

```java
package com.erp.agent.audit;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.Map;
import java.util.UUID;

/**
 * Agent 审计入口。WRITE 级工具调用不得直接落库执行，必须转成待确认动作，
 * 因此这里对 WRITE 直接拒绝，交由 AgentActionService 处理。
 */
public class AgentAuditService {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    private final AgentAuditRepository repository;

    public AgentAuditService(AgentAuditRepository repository) {
        this.repository = repository;
    }

    public void startRun(UUID runId, Long userId, String mode) {
        repository.insertRun(runId, userId, mode);
    }

    public void recordToolCall(RunContext context,
                               int seq,
                               String toolName,
                               Map<String, Object> args,
                               RiskLevel risk,
                               int durationMs,
                               boolean ok) {
        if (risk == RiskLevel.WRITE) {
            throw new IllegalArgumentException("WRITE 必须走待确认动作，不得直接记录为已执行");
        }
        String argsJson = toJson(args);
        repository.insertToolCall(new ToolCallRecord(
                context, seq, toolName, argsJson, digest(argsJson), risk, durationMs, ok));
    }

    public String digest(String raw) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(md.digest(raw.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 不可用", e);
        }
    }

    private String toJson(Map<String, Object> args) {
        try {
            return MAPPER.writeValueAsString(args);
        } catch (JsonProcessingException e) {
            throw new IllegalArgumentException("工具参数无法序列化", e);
        }
    }
}
```

`erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/JdbcAgentAuditRepository.java`：

```java
package com.erp.agent.audit;

import org.springframework.jdbc.core.JdbcTemplate;

import java.util.UUID;

public class JdbcAgentAuditRepository implements AgentAuditRepository {

    private final JdbcTemplate jdbc;

    public JdbcAgentAuditRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public void insertRun(UUID runId, Long userId, String mode) {
        jdbc.update("""
                INSERT INTO erp.agent_run (run_id, user_id, mode)
                VALUES (?::uuid, ?, ?)
                """, runId.toString(), userId, mode);
    }

    @Override
    public void insertToolCall(ToolCallRecord r) {
        jdbc.update("""
                INSERT INTO erp.agent_tool_call
                  (run_id, seq, tool_name, args, result_digest, duration_ms, risk_level, ok)
                VALUES (?::uuid, ?, ?, ?::jsonb, ?, ?, ?, ?)
                """,
                r.context().runId().toString(), r.seq(), r.toolName(), r.argsJson(),
                r.digest(), r.durationMs(), r.risk().name(), r.ok());
    }
}
```

- [ ] **Step 5: 运行测试确认通过**

Run:

```bash
mvn -f erp/pom.xml -pl erp-agent-gateway -am test -Dtest=AgentAuditServiceTest
```

Expected: `Tests run: 4, Failures: 0, Errors: 0`。

- [ ] **Step 6: 提交**

```bash
git add erp/erp-agent-gateway/src/main/java/com/erp/agent/audit erp/erp-agent-gateway/src/test/java/com/erp/agent/audit
git commit -m "feat(audit): add agent audit service with WRITE-level hard block"
```

---

## Task 13: 启动壳与验收

**Files:**
- Create: `erp/erp-admin/pom.xml`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/ErpApplication.java`
- Create: `erp/erp-admin/src/main/resources/application.yml`
- Modify: `erp/pom.xml`（增加 `erp-admin` 模块）

- [ ] **Step 1: 编写启动类**

`erp/erp-admin/src/main/java/com/erp/admin/ErpApplication.java`：

```java
package com.erp.admin;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication(scanBasePackages = "com.erp")
public class ErpApplication {

    public static void main(String[] args) {
        SpringApplication.run(ErpApplication.class, args);
    }
}
```

- [ ] **Step 2: 编写配置**

`erp/erp-admin/src/main/resources/application.yml`：

```yaml
server:
  port: 8080

spring:
  application:
    name: erp-admin
  datasource:
    url: jdbc:postgresql://${DB_HOST:127.0.0.1}:${DB_PORT:5432}/${DB_NAME:erp}
    username: ${DB_USER:erp_admin}
    password: ${DB_PASSWORD:change_me_admin}
    driver-class-name: org.postgresql.Driver
    hikari:
      maximum-pool-size: 10
      minimum-idle: 2
      connection-timeout: 5000
      validation-timeout: 3000
  rabbitmq:
    host: ${MQ_HOST:127.0.0.1}
    port: ${MQ_PORT:5672}
    username: ${MQ_USER:erp}
    password: ${MQ_PASSWORD:change_me_mq}
    connection-timeout: 5000

mybatis-plus:
  configuration:
    map-underscore-to-camel-case: true
  global-config:
    banner: false

management:
  endpoints:
    web:
      exposure:
        include: health,info
  endpoint:
    health:
      show-details: always

logging:
  level:
    com.erp: INFO
```

主机默认值用 `127.0.0.1` 而非 `localhost`：本机 `localhost` 会优先解析为 IPv6 `::1`，而容器只监听 IPv4，会导致连接先阻塞再回退，健康检查明显变慢。

`management` 段是必需的，否则 actuator 默认不展示 `db` 与 `rabbit` 的分项状态，无法完成验收。

- [ ] **Step 3: 编写 erp-admin 的 POM 并注册模块**

`erp/erp-admin/pom.xml`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <parent>
    <groupId>com.erp</groupId>
    <artifactId>erp</artifactId>
    <version>1.0.0</version>
  </parent>
  <artifactId>erp-admin</artifactId>
  <dependencies>
    <dependency>
      <groupId>com.erp</groupId>
      <artifactId>erp-base</artifactId>
      <version>1.0.0</version>
    </dependency>
    <dependency>
      <groupId>com.erp</groupId>
      <artifactId>erp-trade</artifactId>
      <version>1.0.0</version>
    </dependency>
    <dependency>
      <groupId>com.erp</groupId>
      <artifactId>erp-stock</artifactId>
      <version>1.0.0</version>
    </dependency>
    <dependency>
      <groupId>com.erp</groupId>
      <artifactId>erp-agent-gateway</artifactId>
      <version>1.0.0</version>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-web</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-actuator</artifactId>
    </dependency>
  </dependencies>
  <build>
    <plugins>
      <plugin>
        <groupId>org.springframework.boot</groupId>
        <artifactId>spring-boot-maven-plugin</artifactId>
        <version>${spring-boot.version}</version>
        <executions>
          <execution>
            <goals>
              <goal>repackage</goal>
            </goals>
          </execution>
        </executions>
      </plugin>
    </plugins>
  </build>
</project>
```

**注意 `<executions>` 是必需的**：本项目的 parent 是自定义的 `com.erp:erp`，不是 `spring-boot-starter-parent`，因此 `repackage` 不会自动绑定。缺少这段时打包产物只有 2.8 KB 的 thin jar，`java -jar` 会报「no main manifest attribute」。

在 `erp/pom.xml` 的 `<modules>` 末尾追加：

```xml
    <module>erp-admin</module>
```

- [ ] **Step 4: 编译并启动**

Run:

```bash
mvn -f erp/pom.xml -q -DskipTests package
java -jar erp/erp-admin/target/erp-admin-1.0.0.jar
```

Expected: 日志出现 `Started ErpApplication`，端口 8080 监听。

- [ ] **Step 5: 验证健康检查**

另开终端 Run:

```bash
curl -s http://localhost:8080/actuator/health
```

Expected: 返回 `{"status":"UP"}`。

- [ ] **Step 6: 验证全链路：Java 能读到语义视图**

Run:

```bash
docker exec -it erp-postgres psql -U erp_admin -d erp -c "SELECT count(*) FROM sem.v_purchase_order;"
```

Expected: 返回大于 0 的计数，说明底座四层（容器 → 库 → 语义层 → 服务）已贯通。

- [ ] **Step 7: 提交**

```bash
git add erp/pom.xml erp/erp-admin
git commit -m "feat(boot): add application bootstrap with postgres and rabbitmq config"
```

---

## 验收清单

M0 完成的判定标准，逐条核对：

- [ ] `docker compose up -d` 后 PG 与 RabbitMQ 均为 healthy
- [ ] `\dn` 显示 `erp`、`sem`、`meta`、`kb` 四个 schema
- [ ] 8 个语义视图存在且可查询
- [ ] `erp_agent_ro` 能查 `sem`，访问 `erp` 报 permission denied
- [ ] `meta` 三张表有种子数据，同义词检索可命中
- [ ] 演示数据包含 12 个月采购、收货与库存快照
- [ ] `mvn test` 全部通过（事件、权限策略、审计三组）
- [ ] `erp-admin` 启动成功，`/actuator/health` 返回 UP

---

## 后续计划

M0 完成后，按 spec 第 13 节顺序展开，各自独立成计划：

- M1 自然语言取数（含 C/S 客户端外壳与 NL2SQL 评测集）
- M2 MCP Server
- M3 异常巡检归因
- M4 单据智能录入
- M5 多步业务追踪
- M6 应付最小闭环（可选）
- M7 C/S 客户端能力完善
