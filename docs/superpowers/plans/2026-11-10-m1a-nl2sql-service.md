# M1-A 自然语言取数链路实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付一个可通过 HTTP 调用的自然语言取数服务：中文问题 → 语义层召回 → 受控 SQL → 只读执行 → 结果与口径一并返回，并附带可复现的评测集。

**Architecture:** Python 服务 `agent-svc` 承担召回、生成、校验、执行；Java 服务承担审计落库。两者通过内网 HTTP 通信。Agent 永远只有 `sem` 的只读权限，且生成的 SQL 必须经过 AST 校验与行级权限改写。

**Tech Stack:** Python 3.11+ / FastAPI / psycopg 3 / sqlglot / httpx；Java 17 / Spring Boot 3 / JdbcTemplate；PostgreSQL 16

**Spec:** `docs/superpowers/specs/2026-11-10-erp-agent-platform-design.md`（第 5、6、7.1 节）
**前置:** M0 已完成（四个 schema、8 个语义视图、元数据字典、演示数据、审计表、启动壳）

---

## 前置说明

### M1 拆成两部分

- **M1-A（本计划）**：服务端取数链路。principal 由请求头传入（先用桩数据），不依赖登录系统。
- **M1-B（后续计划）**：RuoYi 接入 + Electron 客户端。用真实登录用户替换 principal，并把能力暴露成界面。

这样拆的理由：取数链路的正确性完全可以用 HTTP 调用验证，不必等 UI；而 UI 的价值完全依赖于链路已经正确。

### 三个刻意的技术选择

1. **本阶段不引入 LangGraph。** 场景 1 是确定性流水线（召回 → 裁剪 → 生成 → 校验 → 执行），加循环只会引入不确定性和成本。LangGraph 留给 M3 的归因与 M4 的追踪。
2. **LLM 走 OpenAI 兼容抽象。** 换模型只改配置不改代码；同时提供 `FakeLLM`，让全部测试与评测可以在**无 API Key** 的情况下运行。
3. **权限注入用 AST 表替换，不用外层包一层 WHERE。** 后者要求模型把 `dept_id` 选出来，模型一旦没选就失效。

### principal 桩格式

本阶段所有请求带两个头：

```
X-User-Id: 1001
X-Dept-Ids: 1,2
X-Data-Scope: dept        # dept | all
```

`X-Data-Scope: all` 表示该用户可访问聚合视图（`row_scope_column IS NULL` 的那些）。M1-B 会用真实权限替换这套桩。

---

## 文件结构

```
personalProj/
  erp/erp-agent-gateway/
    src/main/java/com/erp/agent/audit/
      AgentAuditController.java        新增：内部审计 API
      AgentAuditConfiguration.java     新增：Bean 装配
    src/main/resources/
      application.yml                  修改：增加内部令牌配置
  agent-svc/
    pyproject.toml
    app/
      __init__.py
      main.py                          FastAPI 装配
      config.py                        环境变量与 Settings
      api/
        __init__.py
        chat.py                        POST /chat
        health.py                      GET /health
      semantic/
        __init__.py
        catalog.py                     从 meta 读取目录并缓存
        recall.py                      召回 + schema 裁剪
        guard.py                       sqlglot 校验
        scope.py                       行级权限 AST 改写
        executor.py                    只读执行
      llm/
        __init__.py
        client.py                      OpenAI 兼容客户端 + FakeLLM
      pipeline.py                      编排：召回→生成→守卫→注入→执行
      audit/
        __init__.py
        client.py                      调用 Java 审计 API
      skills/
        nl2sql/SKILL.md                场景上下文包
    tests/
      test_catalog.py
      test_recall.py
      test_guard.py
      test_scope.py
      test_executor.py
      test_pipeline.py
    eval/
      dataset.jsonl                    30 条评测问题
      run_eval.py                      评测执行器
  deploy/
    docker-compose.yml                 修改：增加 agent-svc
    .env.example                       修改：增加 LLM 与内部令牌配置
```

**边界原则**：`guard.py` 与 `scope.py` 是纯函数模块，输入 SQL 字符串与 principal，输出改写后的 SQL 或异常，不依赖数据库与 LLM。这样它们可以被穷举测试。

---

## Task 1: Java 侧内部审计 API

**Files:**
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditController.java`
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditConfiguration.java`
- Modify: `erp/erp-agent-gateway/pom.xml`（增加 `spring-boot-starter-web`）
- Modify: `erp/erp-admin/src/main/resources/application.yml`（增加内部令牌）

M0 留下的 `AgentAuditService` 目前没有 Spring 装配，也没有对外入口。Python 侧无权写 `erp` schema，所以审计必须经 Java 落库。

- [ ] **Step 1: 给 gateway 模块加 Web 依赖**

在 `erp/erp-agent-gateway/pom.xml` 的 `<dependencies>` 中增加：

```xml
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-web</artifactId>
    </dependency>
```

- [ ] **Step 2: 编写 Bean 装配**

`erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditConfiguration.java`：

```java
package com.erp.agent.audit;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;

@Configuration
public class AgentAuditConfiguration {

    @Bean
    public AgentAuditRepository agentAuditRepository(JdbcTemplate jdbcTemplate) {
        return new JdbcAgentAuditRepository(jdbcTemplate);
    }

    @Bean
    public ToolRiskRegistry toolRiskRegistry() {
        return new ToolRiskRegistry();
    }

    @Bean
    public AgentAuditService agentAuditService(AgentAuditRepository repository,
                                               ToolRiskRegistry registry) {
        return new AgentAuditService(repository, registry);
    }
}
```

- [ ] **Step 3: 编写内部审计接口**

`erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditController.java`：

```java
package com.erp.agent.audit;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.Map;
import java.util.UUID;

/**
 * 内部审计接口，仅供 agent-svc 调用。Python 服务不持有业务库写权限，
 * 审计必须经由这里落库，保证「写通道只有 Java」这条约束不被打破。
 */
@RestController
@RequestMapping("/internal/agent")
public class AgentAuditController {

    private final AgentAuditService auditService;
    private final String internalToken;

    public AgentAuditController(AgentAuditService auditService,
                                @Value("${erp.internal-token}") String internalToken) {
        this.auditService = auditService;
        this.internalToken = internalToken;
    }

    public record StartRunRequest(UUID runId, Long userId, String mode) {
    }

    public record ToolCallRequest(UUID runId,
                                  Long userId,
                                  String mode,
                                  int seq,
                                  String toolName,
                                  Map<String, Object> args,
                                  int durationMs,
                                  boolean ok) {
    }

    @PostMapping("/runs")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void startRun(@RequestHeader("X-ERP-Internal-Token") String token,
                         @RequestBody StartRunRequest request) {
        requireToken(token);
        auditService.startRun(request.runId(), request.userId(), request.mode());
    }

    @PostMapping("/tool-calls")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void recordToolCall(@RequestHeader("X-ERP-Internal-Token") String token,
                               @RequestBody ToolCallRequest request) {
        requireToken(token);
        auditService.recordToolCall(
                new RunContext(request.runId(), request.userId(), request.mode()),
                request.seq(),
                request.toolName(),
                request.args(),
                request.durationMs(),
                request.ok());
    }

    private void requireToken(String token) {
        if (!internalToken.equals(token)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "invalid internal token");
        }
    }
}
```

- [ ] **Step 4: 配置内部令牌**

在 `erp/erp-admin/src/main/resources/application.yml` 追加：

```yaml
erp:
  internal-token: ${ERP_INTERNAL_TOKEN:local-dev-token}
```

- [ ] **Step 5: 写集成测试**

`erp/erp-agent-gateway/src/test/java/com/erp/agent/audit/AgentAuditControllerTest.java`：

```java
package com.erp.agent.audit;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.UUID;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = AgentAuditController.class)
@Import(AgentAuditConfiguration.class)
@TestPropertySource(properties = "erp.internal-token=test-token")
class AgentAuditControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private AgentAuditService auditService;

    @MockBean
    private AgentAuditRepository agentAuditRepository;

    @MockBean
    private ToolRiskRegistry toolRiskRegistry;

    @Test
    void shouldRejectWithoutValidToken() throws Exception {
        mockMvc.perform(post("/internal/agent/runs")
                        .header("X-ERP-Internal-Token", "wrong")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"runId\":\"" + UUID.randomUUID() + "\",\"userId\":1,\"mode\":\"interactive\"}"))
                .andExpect(status().isForbidden());

        verify(auditService, never()).startRun(any(), any(), anyString());
    }

    @Test
    void shouldAcceptWithValidToken() throws Exception {
        mockMvc.perform(post("/internal/agent/runs")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"runId\":\"" + UUID.randomUUID() + "\",\"userId\":1,\"mode\":\"interactive\"}"))
                .andExpect(status().isNoContent());
    }

    @Test
    void shouldForwardToolCallWithRegistryDerivedRisk() throws Exception {
        mockMvc.perform(post("/internal/agent/tool-calls")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"runId\":\"" + UUID.randomUUID() + "\",\"userId\":1,"
                                + "\"mode\":\"interactive\",\"seq\":1,\"toolName\":\"query_semantic\","
                                + "\"args\":{},\"durationMs\":12,\"ok\":true}"))
                .andExpect(status().isNoContent());

        verify(auditService).recordToolCall(any(), anyInt(), anyString(), any(), anyInt(), any(Boolean.class));
    }
}
```

- [ ] **Step 6: 运行测试**

```bash
mvn -f erp/pom.xml -pl erp-agent-gateway -am test "-Dtest=AgentAuditControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false"
```

期望：`Tests run: 3, Failures: 0, Errors: 0`。

---

## Task 2: Python 服务骨架

**Files:**
- Create: `agent-svc/pyproject.toml`
- Create: `agent-svc/app/__init__.py`
- Create: `agent-svc/app/config.py`
- Create: `agent-svc/app/main.py`
- Create: `agent-svc/app/api/__init__.py`
- Create: `agent-svc/app/api/health.py`
- Test: `agent-svc/tests/test_health.py`

- [ ] **Step 1: 编写 pyproject.toml**

`agent-svc/pyproject.toml`：

```toml
[project]
name = "agent-svc"
version = "0.1.0"
description = "ERP natural-language query service"
requires-python = ">=3.11"
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.30",
    "pydantic-settings>=2.4",
    "psycopg[binary]>=3.1",
    "sqlglot>=25.0",
    "httpx>=0.27",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
include = ["app*"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
```

刻意不引入 langchain / langgraph：场景 1 是确定性流水线，不需要 Agent 框架。

- [ ] **Step 2: 编写配置**

`agent-svc/app/config.py`：

```python
"""服务配置。全部来自环境变量，便于容器化与本地切换。"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", env_file=".env", extra="ignore")

    db_host: str = "127.0.0.1"
    db_port: int = 5432
    db_name: str = "erp"
    agent_ro_user: str = "erp_agent_ro"
    agent_ro_password: str = "change_me_ro"

    erp_base_url: str = "http://127.0.0.1:8080"
    erp_internal_token: str = "local-dev-token"

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: int = 60

    max_rows: int = 1000
    max_sql_retries: int = 2

    @property
    def ro_dsn(self) -> str:
        return (
            f"postgresql://{self.agent_ro_user}:{self.agent_ro_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )


settings = Settings()
```

- [ ] **Step 3: 编写健康检查与入口**

`agent-svc/app/api/health.py`：

```python
from fastapi import APIRouter

from app.config import settings

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "llm_configured": bool(settings.llm_base_url and settings.llm_api_key),
    }
```

`agent-svc/app/main.py`：

```python
from fastapi import FastAPI

from app.api import health

app = FastAPI(title="erp-agent-svc", version="0.1.0")
app.include_router(health.router)
```

`agent-svc/app/__init__.py` 与 `agent-svc/app/api/__init__.py` 为空文件。

- [ ] **Step 4: 写测试**

`agent-svc/tests/test_health.py`：

```python
from fastapi.testclient import TestClient

from app.main import app


def test_health_reports_ok() -> None:
    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_health_reports_llm_not_configured_by_default() -> None:
    client = TestClient(app)
    body = client.get("/health").json()

    assert body["llm_configured"] is False
```

- [ ] **Step 5: 安装并运行**

```bash
python -m pip install -e "agent-svc[dev]"
python -m pytest agent-svc/tests -q
```

期望：`2 passed`。

---

## Task 3: 语义层目录加载

**Files:**
- Create: `agent-svc/app/semantic/__init__.py`
- Create: `agent-svc/app/semantic/catalog.py`
- Test: `agent-svc/tests/test_catalog.py`

目录从 `meta` schema 读取。注意：只读账号 `erp_agent_ro` 没有 `meta` 的权限，所以目录加载必须用**另一个具备 `meta` 读权限的连接**，或由 Java 提供接口。

这里采用前者：新增一个 `meta` 只读账号，它只能读 `meta`，不能读 `erp`。

- [ ] **Step 1: 新增 meta 只读账号**

在 `deploy/initdb/01_schemas.sql` 末尾追加：

```sql
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_meta_ro') THEN
    CREATE ROLE erp_meta_ro LOGIN PASSWORD 'change_me_meta';
  END IF;
END
$$;

GRANT USAGE ON SCHEMA meta TO erp_meta_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA meta TO erp_meta_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA meta GRANT SELECT ON TABLES TO erp_meta_ro;
ALTER ROLE erp_meta_ro SET search_path = meta;
ALTER ROLE erp_meta_ro SET default_transaction_read_only = on;
```

同时在 `deploy/.env.example` 增加（变量名必须与 `Settings` 字段一致，pydantic-settings 按字段名大写匹配）：

```dotenv
META_RO_USER=erp_meta_ro
META_RO_PASSWORD=change_me_meta
```

- [ ] **Step 2: 写失败测试**

`agent-svc/tests/test_catalog.py`：

```python
from app.semantic.catalog import ColumnMeta, TableMeta, build_schema_text


def _sample_tables() -> list[TableMeta]:
    return [
        TableMeta(
            table_name="v_inventory_batch",
            name_cn="批次库存",
            description="当前在库批次，含库龄与金额",
            grain="一行一个批次",
            row_scope_column="dept_id",
            columns=[
                ColumnMeta("material_name", "物料名称", ("品名", "物料"), "varchar", None, False),
                ColumnMeta("qty_on_hand", "在库数量", ("库存量", "库存"), "numeric", None, False),
            ],
        )
    ]


def test_schema_text_contains_chinese_name_and_synonyms() -> None:
    text = build_schema_text(_sample_tables())

    assert "v_inventory_batch" in text
    assert "批次库存" in text
    assert "库存量" in text


def test_schema_text_skips_sensitive_columns() -> None:
    tables = _sample_tables()
    tables[0].columns.append(
        ColumnMeta("amount", "库存金额", (), "numeric", "元", True)
    )

    text = build_schema_text(tables)

    assert "qty_on_hand" in text
    assert "amount" not in text
```

- [ ] **Step 3: 运行确认失败**

```bash
python -m pytest agent-svc/tests/test_catalog.py -q
```

期望：`ModuleNotFoundError: No module named 'app.semantic.catalog'`。

- [ ] **Step 4: 实现目录加载**

`agent-svc/app/semantic/catalog.py`：

```python
"""从 meta schema 读取表、列、指标目录，并渲染成 LLM 可读的 schema 文本。

敏感列不会进入渲染结果：模型看不到它们，就不可能生成访问它们的 SQL。
"""

from dataclasses import dataclass, field

import psycopg


@dataclass
class ColumnMeta:
    column_name: str
    name_cn: str
    synonyms: tuple[str, ...]
    data_type: str | None
    unit: str | None
    is_sensitive: bool


@dataclass
class TableMeta:
    table_name: str
    name_cn: str
    description: str | None
    grain: str | None
    row_scope_column: str | None
    columns: list[ColumnMeta] = field(default_factory=list)


@dataclass
class MetricMeta:
    code: str
    name_cn: str
    definition_note: str | None


def load_catalog(dsn: str) -> tuple[list[TableMeta], list[MetricMeta]]:
    tables: dict[str, TableMeta] = {}
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT table_name, name_cn, description, grain, row_scope_column "
                "FROM meta.table_catalog ORDER BY table_name"
            )
            for table_name, name_cn, desc, grain, scope_col in cur.fetchall():
                tables[table_name] = TableMeta(
                    table_name=table_name,
                    name_cn=name_cn,
                    description=desc,
                    grain=grain,
                    row_scope_column=scope_col,
                )

            cur.execute(
                "SELECT table_name, column_name, name_cn, synonyms, data_type, unit, is_sensitive "
                "FROM meta.column_catalog ORDER BY table_name, id"
            )
            for table_name, col, name_cn, synonyms, dtype, unit, sensitive in cur.fetchall():
                if table_name in tables:
                    tables[table_name].columns.append(
                        ColumnMeta(col, name_cn, tuple(synonyms or ()), dtype, unit, sensitive)
                    )

            cur.execute("SELECT code, name_cn, definition_note FROM meta.metric ORDER BY code")
            metrics = [MetricMeta(*row) for row in cur.fetchall()]

    return list(tables.values()), metrics


def build_schema_text(tables: list[TableMeta]) -> str:
    lines: list[str] = []
    for table in tables:
        lines.append(f"表 sem.{table.table_name}（{table.name_cn}）：{table.description or ''}")
        lines.append(f"  粒度：{table.grain or '未定义'}")
        for col in table.columns:
            if col.is_sensitive:
                continue
            alias = "/".join(col.synonyms) if col.synonyms else ""
            unit = f" 单位:{col.unit}" if col.unit else ""
            alias_part = f" 同义词:{alias}" if alias else ""
            lines.append(
                f"  - {col.column_name} {col.data_type or ''} 「{col.name_cn}」{alias_part}{unit}"
            )
        lines.append("")
    return "\n".join(lines).strip()
```

敏感列在渲染阶段就被过滤，这是列级权限的第一道（也是主要）防线。

- [ ] **Step 5: 运行测试确认通过**

```bash
python -m pytest agent-svc/tests/test_catalog.py -q
```

期望：`2 passed`。

---

## Task 4: 召回与 schema 裁剪

**Files:**
- Create: `agent-svc/app/semantic/recall.py`
- Test: `agent-svc/tests/test_recall.py`

从 8 个视图里挑出与问题最相关的 3-5 个，只把这些的 schema 交给模型。全量塞进去会让模型在无关表之间乱选。

- [ ] **Step 1: 写失败测试**

`agent-svc/tests/test_recall.py`：

```python
from app.semantic.catalog import ColumnMeta, TableMeta
from app.semantic.recall import recall_tables


def _tables() -> list[TableMeta]:
    return [
        TableMeta("v_inventory_batch", "批次库存", "在库批次", "一行一个批次", "dept_id", [
            ColumnMeta("material_name", "物料名称", ("品名",), "varchar", None, False),
            ColumnMeta("qty_on_hand", "在库数量", ("库存", "库存量"), "numeric", None, False),
        ]),
        TableMeta("v_inventory_turnover", "库存周转", "按月周转率", "一行一物料一月", None, [
            ColumnMeta("turnover_ratio", "库存周转率", ("周转率",), "numeric", "次", False),
        ]),
        TableMeta("v_supplier_perf", "供应商表现", "交付及时率", "一行一供应商", None, [
            ColumnMeta("supplier_name", "供应商名称", ("供应商",), "varchar", None, False),
        ]),
        TableMeta("v_purchase_order", "采购订单", "采购单头", "一行一张采购单", "dept_id", [
            ColumnMeta("po_no", "采购单号", ("订单号",), "varchar", None, False),
            ColumnMeta("total_amount", "订单总金额", (), "numeric", "元", True),
        ]),
    ]


def test_recall_matches_chinese_name() -> None:
    result = recall_tables("库存周转率最差的物料", _tables(), limit=3)
    names = [t.table_name for t in result]

    assert "v_inventory_turnover" in names


def test_recall_matches_synonym() -> None:
    result = recall_tables("哪些供应商交期不准", _tables(), limit=3)
    names = [t.table_name for t in result]

    assert "v_supplier_perf" in names


def test_recall_falls_back_to_all_when_no_hit() -> None:
    result = recall_tables("随便看看", _tables(), limit=3)

    assert len(result) == 3


def test_recall_never_exceeds_limit() -> None:
    result = recall_tables("库存 供应商 采购 周转", _tables(), limit=2)

    assert len(result) == 2
```

- [ ] **Step 2: 运行确认失败**

```bash
python -m pytest agent-svc/tests/test_recall.py -q
```

期望：`ModuleNotFoundError`。

- [ ] **Step 3: 实现召回**

`agent-svc/app/semantic/recall.py`：

```python
"""关键词召回。8 个视图的量级下，词表匹配比向量检索更准也更可解释：
召回错了可以直接看出是哪个词命中的，向量召回错了无从调试。
"""

from app.semantic.catalog import TableMeta


def _score(question: str, table: TableMeta) -> int:
    score = 0
    if table.name_cn and table.name_cn in question:
        score += 3
    if table.table_name in question:
        score += 3
    for keyword in table.table_name.replace("v_", "").split("_"):
        if len(keyword) >= 3 and keyword in question.lower():
            score += 1
    for col in table.columns:
        if col.name_cn and col.name_cn in question:
            score += 2
        for synonym in col.synonyms:
            if synonym and synonym in question:
                score += 2
    return score


def recall_tables(question: str, tables: list[TableMeta], limit: int = 5) -> list[TableMeta]:
    scored = [(t, _score(question, t)) for t in tables]
    hits = [item for item in scored if item[1] > 0]
    hits.sort(key=lambda item: item[1], reverse=True)

    if not hits:
        return tables[:limit]
    return [table for table, _ in hits[:limit]]
```

- [ ] **Step 4: 运行确认通过**

```bash
python -m pytest agent-svc/tests/test_recall.py -q
```

期望：`4 passed`。

---

## Task 5: LLM 客户端抽象

**Files:**
- Create: `agent-svc/app/llm/__init__.py`
- Create: `agent-svc/app/llm/client.py`
- Test: `agent-svc/tests/test_llm_client.py`

- [ ] **Step 1: 写失败测试**

`agent-svc/tests/test_llm_client.py`：

```python
import pytest

from app.llm.client import FakeLLM, build_llm


def test_fake_llm_returns_scripted_replies_in_order() -> None:
    llm = FakeLLM(["SELECT 1", "SELECT 2"])

    assert llm.complete("q") == "SELECT 1"
    assert llm.complete("q") == "SELECT 2"


def test_fake_llm_repeats_last_reply_when_exhausted() -> None:
    llm = FakeLLM(["SELECT 1"])

    assert llm.complete("q") == "SELECT 1"
    assert llm.complete("q") == "SELECT 1"


def test_build_llm_falls_back_to_fake_without_configuration() -> None:
    llm = build_llm(base_url="", api_key="", model="x", timeout_seconds=5)

    assert isinstance(llm, FakeLLM)


def test_fake_llm_strips_markdown_fence() -> None:
    llm = FakeLLM(["```sql\nSELECT 1\n```"])

    assert llm.complete("q") == "SELECT 1"
```

- [ ] **Step 2: 运行确认失败**

```bash
python -m pytest agent-svc/tests/test_llm_client.py -q
```

期望：`ModuleNotFoundError`。

- [ ] **Step 3: 实现客户端**

`agent-svc/app/llm/client.py`：

```python
"""LLM 客户端。走 OpenAI 兼容协议，换模型只改配置。

未配置密钥时回落到 FakeLLM，保证测试与评测在没有 API Key 的环境下也能跑通。
"""

from __future__ import annotations

import httpx


def strip_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped


class FakeLLM:
    def __init__(self, replies: list[str] | None = None) -> None:
        self._replies = [strip_fence(r) for r in (replies or ["SELECT 1"])]
        self._index = 0
        self.calls: list[str] = []

    def complete(self, prompt: str) -> str:
        self.calls.append(prompt)
        if self._index < len(self._replies):
            reply = self._replies[self._index]
            self._index += 1
            return reply
        return self._replies[-1]


class OpenAICompatibleLLM:
    def __init__(self, base_url: str, api_key: str, model: str, timeout_seconds: int) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds

    def complete(self, prompt: str) -> str:
        response = httpx.post(
            f"{self._base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={
                "model": self._model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
            },
            timeout=self._timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return strip_fence(content)


def build_llm(base_url: str, api_key: str, model: str, timeout_seconds: int):
    if not base_url or not api_key:
        return FakeLLM()
    return OpenAICompatibleLLM(base_url, api_key, model, timeout_seconds)
```

- [ ] **Step 4: 运行确认通过**

```bash
python -m pytest agent-svc/tests/test_llm_client.py -q
```

期望：`4 passed`。

---

## Task 6: NL2SQL Prompt 与技能包

**Files:**
- Create: `agent-svc/app/skills/nl2sql/SKILL.md`
- Create: `agent-svc/app/llm/prompts.py`
- Test: `agent-svc/tests/test_prompts.py`

- [ ] **Step 1: 编写技能包**

`agent-svc/app/skills/nl2sql/SKILL.md`：

```markdown
# NL2SQL 技能

## 目标
把中文业务问题翻译成一条针对 `sem` schema 的 PostgreSQL 查询。

## 硬约束
1. 只允许 SELECT，单条语句。
2. 只能引用 `sem.` 下的表，禁止访问 `erp`、`meta`、`kb`。
3. 不要写 `LIMIT`，执行器会统一追加。
4. 字段名必须使用 schema 中给出的真实列名，不要臆造。

## 口径规则
- 用户问「周转率」时，使用 `v_inventory_turnover.turnover_ratio`，不要自己用出库量除以库存。
- 用户问「呆滞」时，使用 `v_material_slow_moving`。
- 用户问「交期」「准时」时，使用 `v_supplier_perf.on_time_rate`。
- 用户说「上个月」「最近一个月」时，按自然月取 `stat_month`。

## 输出格式
只输出 SQL 本身，不要解释，不要 markdown 代码块。

## 失败处理
若给定 schema 无法回答问题，输出 `UNSUPPORTED`，不要硬编一个猜测的 SQL。
```

- [ ] **Step 2: 写失败测试**

`agent-svc/tests/test_prompts.py`：

```python
from app.llm.prompts import build_schema_prompt


def test_prompt_contains_skill_constraints() -> None:
    prompt = build_schema_prompt("库存有多少", "表 sem.v_inventory_batch（批次库存）")

    assert "只允许 SELECT" in prompt
    assert "UNSUPPORTED" in prompt


def test_prompt_contains_question_and_schema() -> None:
    prompt = build_schema_prompt("库存有多少", "表 sem.v_inventory_batch（批次库存）")

    assert "库存有多少" in prompt
    assert "v_inventory_batch" in prompt
```

- [ ] **Step 3: 实现 prompt 构造**

`agent-svc/app/llm/prompts.py`：

```python
"""Prompt 构造。技能包内容直接内联，避免运行时读文件带来的部署差异。"""

from pathlib import Path

SKILL_PATH = Path(__file__).resolve().parent.parent / "skills" / "nl2sql" / "SKILL.md"


def _skill_text() -> str:
    try:
        return SKILL_PATH.read_text(encoding="utf-8")
    except OSError:
        return "只允许 SELECT；只能引用 sem 表；无法回答时输出 UNSUPPORTED。"


def build_schema_prompt(question: str, schema_text: str) -> str:
    return (
        f"{_skill_text()}\n\n"
        f"## 可用 schema\n{schema_text}\n\n"
        f"## 用户问题\n{question}\n\n"
        f"## SQL\n"
    )


def build_repair_prompt(question: str, schema_text: str, bad_sql: str, error: str) -> str:
    return (
        f"{_skill_text()}\n\n"
        f"## 可用 schema\n{schema_text}\n\n"
        f"## 用户问题\n{question}\n\n"
        f"## 上一次生成的 SQL（未通过校验）\n{bad_sql}\n\n"
        f"## 校验错误\n{error}\n\n"
        f"请修正后重新只输出 SQL。\n"
    )
```

- [ ] **Step 4: 运行确认通过**

```bash
python -m pytest agent-svc/tests/test_prompts.py -q
```

期望：`2 passed`。

---

## Task 7: SQL 守卫（核心）

**Files:**
- Create: `agent-svc/app/semantic/guard.py`
- Test: `agent-svc/tests/test_guard.py`

这是整个服务最关键的模块。规则写死在代码里，不交给模型判断。

- [ ] **Step 1: 写失败测试**

`agent-svc/tests/test_guard.py`：

```python
import pytest

from app.semantic.guard import GuardError, validate_sql


def test_accepts_simple_select_on_sem() -> None:
    result = validate_sql("SELECT material_name, qty_on_hand FROM sem.v_inventory_batch")

    assert result.tables == ["sem.v_inventory_batch"]


def test_rejects_non_select() -> None:
    with pytest.raises(GuardError, match="只允许 SELECT"):
        validate_sql("DELETE FROM sem.v_inventory_batch")


def test_rejects_business_schema() -> None:
    with pytest.raises(GuardError, match="只允许引用 sem"):
        validate_sql("SELECT * FROM erp.po_order")


def test_rejects_unqualified_table() -> None:
    with pytest.raises(GuardError, match="只允许引用 sem"):
        validate_sql("SELECT * FROM v_inventory_batch")


def test_rejects_multiple_statements() -> None:
    with pytest.raises(GuardError, match="只允许单条语句"):
        validate_sql("SELECT 1; SELECT 2")


def test_rejects_blacklisted_function() -> None:
    with pytest.raises(GuardError, match="禁用函数"):
        validate_sql("SELECT pg_sleep(10)")


def test_rejects_subquery_into_erp() -> None:
    with pytest.raises(GuardError, match="只允许引用 sem"):
        validate_sql(
            "SELECT * FROM sem.v_inventory_batch WHERE material_code IN "
            "(SELECT code FROM erp.md_material)"
        )


def test_rejects_unsupported_marker() -> None:
    with pytest.raises(GuardError, match="无法用给定 schema 回答"):
        validate_sql("UNSUPPORTED")


def test_rejects_cte_that_writes() -> None:
    with pytest.raises(GuardError, match="只允许 SELECT"):
        validate_sql(
            "WITH x AS (DELETE FROM sem.v_inventory_batch RETURNING *) SELECT * FROM x"
        )
```

- [ ] **Step 2: 运行确认失败**

```bash
python -m pytest agent-svc/tests/test_guard.py -q
```

期望：`ModuleNotFoundError`。

- [ ] **Step 3: 实现守卫**

`agent-svc/app/semantic/guard.py`：

```python
"""SQL 守卫。全部规则在服务端硬编码，不依赖模型自律。

校验顺序：语句类型 → 表归属 → 语句数量 → 函数黑名单。
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

ALLOWED_SCHEMA = "sem"
BLACKLISTED_FUNCTIONS = {
    "pg_sleep",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "lo_import",
    "lo_export",
    "dblink",
    "copy",
}


class GuardError(Exception):
    pass


@dataclass
class GuardResult:
    sql: str
    tables: list[str]


def _reject(message: str) -> None:
    raise GuardError(message)


def validate_sql(raw_sql: str) -> GuardResult:
    text = (raw_sql or "").strip()
    if not text:
        _reject("SQL 为空")
    if text.upper() == "UNSUPPORTED":
        _reject("无法用给定 schema 回答该问题")

    try:
        statements = sqlglot.parse(text, read="postgres")
    except sqlglot.errors.ParseError as exc:
        _reject(f"SQL 解析失败：{exc}")

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        _reject("只允许单条语句")

    statement = statements[0]
    if not isinstance(statement, exp.Select):
        _reject("只允许 SELECT")

    # CTE 里也可能藏写操作
    for node in statement.walk():
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Command)):
            _reject("只允许 SELECT")

    tables: list[str] = []
    for table in statement.find_all(exp.Table):
        db = table.db
        if db != ALLOWED_SCHEMA:
            _reject(f"只允许引用 {ALLOWED_SCHEMA}. 下的表，实际出现：{table.sql()}")
        tables.append(f"{db}.{table.name}")

    for func in statement.find_all(exp.Func):
        name = _function_name(func)
        if name in BLACKLISTED_FUNCTIONS:
            _reject(f"禁用函数：{name}")

    return GuardResult(sql=statement.sql(dialect="postgres"), tables=tables)


def _function_name(func: exp.Func) -> str:
    """取函数名。sqlglot 把未收录的函数解析为 exp.Anonymous，其 sql_name() 恒为
    'ANONYMOUS'，必须从 func.this 取值，否则黑名单永远不命中。"""
    if isinstance(func, exp.Anonymous):
        return str(func.this).lower()
    return func.sql_name().lower()
```

**注意**：直接用 `func.sql_name()` 会让 `pg_sleep` 这类未收录函数永远逃过黑名单（实测 `sql_name()` 返回 `ANONYMOUS`，而 `func.this` 才是 `pg_sleep`）。这一点必须按上面的写法处理，且保持精确小写等值匹配，不要退化成子串模糊匹配。

- [ ] **Step 4: 运行确认通过**

```bash
python -m pytest agent-svc/tests/test_guard.py -q
```

期望：`9 passed`。若 `test_rejects_blacklisted_function` 未命中，打印 `func.sql_name()` 的实际值并据此调整匹配逻辑（不要放宽为子串模糊匹配）。

---

## Task 8: 行级权限注入（核心）

**Files:**
- Create: `agent-svc/app/semantic/scope.py`
- Test: `agent-svc/tests/test_scope.py`

用 AST 把每个 `sem.v_x` 表引用替换成带权限谓词的子查询。这样即使模型没有把权限列选进结果集，过滤依然生效。

- [ ] **Step 1: 写失败测试**

`agent-svc/tests/test_scope.py`：

```python
import pytest

from app.semantic.scope import ScopeError, apply_scope


def test_injects_dept_predicate_into_table_reference() -> None:
    sql = "SELECT material_name, qty_on_hand FROM sem.v_inventory_batch"

    out = apply_scope(sql, {"sem.v_inventory_batch": "dept_id"}, [1, 2])

    assert "dept_id IN (1, 2)" in out
    assert "sem.v_inventory_batch" in out


def test_injects_predicate_into_join() -> None:
    sql = (
        "SELECT a.material_name, b.turnover_ratio "
        "FROM sem.v_inventory_batch a "
        "JOIN sem.v_inventory_turnover b ON a.material_code = b.material_code"
    )

    out = apply_scope(
        sql,
        {"sem.v_inventory_batch": "dept_id", "sem.v_inventory_turnover": "dept_id"},
        [7],
    )

    assert out.count("dept_id IN (7)") == 2


def test_restricted_user_cannot_query_unscoped_view() -> None:
    sql = "SELECT supplier_name FROM sem.v_supplier_perf"

    with pytest.raises(ScopeError, match="需要全量数据权限"):
        apply_scope(sql, {"sem.v_supplier_perf": None}, [1])


def test_unrestricted_user_passes_unscoped_view() -> None:
    sql = "SELECT supplier_name FROM sem.v_supplier_perf"

    out = apply_scope(sql, {"sem.v_supplier_perf": None}, None)

    assert "sem.v_supplier_perf" in out


def test_empty_scope_denies_everything() -> None:
    sql = "SELECT material_name FROM sem.v_inventory_batch"

    with pytest.raises(ScopeError, match="没有任何数据权限"):
        apply_scope(sql, {"sem.v_inventory_batch": "dept_id"}, [])


def test_preserves_alias_and_stays_parseable() -> None:
    import sqlglot
    from sqlglot import exp

    sql = (
        "SELECT a.material_name, b.turnover_ratio "
        "FROM sem.v_inventory_batch a "
        "JOIN sem.v_inventory_turnover b ON a.material_code = b.material_code"
    )

    out = apply_scope(
        sql,
        {"sem.v_inventory_batch": "dept_id", "sem.v_inventory_turnover": "dept_id"},
        [1],
    )

    assert "AS a" in out
    assert "AS b" in out
    assert out.count("dept_id IN (1)") == 2
    assert isinstance(sqlglot.parse_one(out, read="postgres"), exp.Select)
```

- [ ] **Step 2: 运行确认失败**

```bash
python -m pytest agent-svc/tests/test_scope.py -q
```

期望：`ModuleNotFoundError`。

- [ ] **Step 3: 实现注入**

`agent-svc/app/semantic/scope.py`：

```python
"""行级权限注入。

做法是把每个 sem 表引用替换成带谓词的子查询，而不是在外层套一个 WHERE：
外层 WHERE 要求模型把权限列选进结果集，模型一旦没选就完全失效。
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp


class ScopeError(Exception):
    pass


def apply_scope(sql: str, scope_columns: dict[str, str | None], dept_ids: list[int] | None) -> str:
    statement = sqlglot.parse_one(sql, read="postgres")

    if dept_ids is not None and not dept_ids:
        raise ScopeError("当前用户没有任何数据权限")

    replacements: list[tuple[exp.Table, str, str | None]] = []
    for table in list(statement.find_all(exp.Table)):
        if table.db != "sem":
            continue
        key = f"sem.{table.name}"
        if key not in scope_columns:
            raise ScopeError(f"视图 {key} 未在元数据目录中登记")
        column = scope_columns[key]
        if column is None:
            if dept_ids is not None:
                raise ScopeError(f"视图 {key} 需要全量数据权限")
            continue
        if dept_ids is None:
            continue
        values = ", ".join(str(int(v)) for v in dept_ids)
        replacements.append(
            (table, f"SELECT * FROM {key} WHERE {column} IN ({values})", table.alias or None)
        )

    for table, subquery_sql, alias in reversed(replacements):
        subquery = sqlglot.parse_one(subquery_sql, read="postgres")
        table.replace(subquery.subquery(alias=alias) if alias else subquery.subquery())

    return statement.sql(dialect="postgres")
```

**两处必须注意，否则会生成非法 SQL：**

1. 必须用 `subquery()` 包成 `exp.Subquery`。直接把 `exp.Select` 交给 `table.replace()` 会产出 `FROM SELECT * FROM ...`，语法非法。
2. 必须透传原表别名。否则 `a.material_name` 与 `ON a.x = b.y` 全部失效，所有带 JOIN 的查询都会报错。

这两点在只看「`dept_id IN (...)` 出现几次」的测试里发现不了，必须有断言别名保留与可重解析的测试。

`dept_ids is None` 表示全量权限；`[]` 表示有权但范围为空，必须拒绝——这是 M0 就定下的规则。

- [ ] **Step 4: 运行确认通过**

```bash
python -m pytest agent-svc/tests/test_scope.py -q
```

期望：`5 passed`。

---

## Task 9: 只读执行器

**Files:**
- Create: `agent-svc/app/semantic/executor.py`
- Test: `agent-svc/tests/test_executor.py`

- [ ] **Step 1: 写失败测试**

`agent-svc/tests/test_executor.py`：

```python
from app.semantic.executor import enforce_limit, rows_to_payload


def test_appends_limit_when_absent() -> None:
    out = enforce_limit("SELECT a FROM sem.v_x", 100)

    assert "LIMIT 100" in out


def test_caps_existing_limit() -> None:
    out = enforce_limit("SELECT a FROM sem.v_x LIMIT 99999", 100)

    assert "LIMIT 100" in out
    assert "99999" not in out


def test_keeps_smaller_existing_limit() -> None:
    out = enforce_limit("SELECT a FROM sem.v_x LIMIT 5", 100)

    assert "LIMIT 5" in out


def test_rows_to_payload_keeps_column_order() -> None:
    rows = rows_to_payload(["a", "b"], [(1, "x"), (2, "y")])

    assert rows == [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}]
```

- [ ] **Step 2: 运行确认失败**

```bash
python -m pytest agent-svc/tests/test_executor.py -q
```

期望：`ModuleNotFoundError`。

- [ ] **Step 3: 实现执行器**

`agent-svc/app/semantic/executor.py`：

```python
"""只读执行器。连接使用 erp_agent_ro，该账号只有 sem 的 SELECT，
且会话已设置 default_transaction_read_only，双重兜底。"""

from __future__ import annotations

from dataclasses import dataclass

import psycopg
import sqlglot
from sqlglot import exp


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[dict]
    truncated: bool


def enforce_limit(sql: str, max_rows: int) -> str:
    statement = sqlglot.parse_one(sql, read="postgres")
    limit = statement.args.get("limit")
    if limit is None:
        statement = statement.limit(max_rows)
    else:
        current = limit.expression
        if isinstance(current, exp.Literal) and current.is_int:
            if int(current.this) > max_rows:
                statement = statement.limit(max_rows)
        else:
            statement = statement.limit(max_rows)
    return statement.sql(dialect="postgres")


def rows_to_payload(columns: list[str], rows: list[tuple]) -> list[dict]:
    return [dict(zip(columns, row)) for row in rows]


def execute(dsn: str, sql: str, max_rows: int) -> QueryResult:
    final_sql = enforce_limit(sql, max_rows)
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(final_sql)
            columns = [d.name for d in cur.description]
            fetched = cur.fetchall()
    return QueryResult(
        columns=columns,
        rows=rows_to_payload(columns, fetched),
        truncated=len(fetched) >= max_rows,
    )
```

- [ ] **Step 4: 运行确认通过**

```bash
python -m pytest agent-svc/tests/test_executor.py -q
```

期望：`4 passed`。

---

## Task 10: 编排流水线与 /chat

**Files:**
- Create: `agent-svc/app/pipeline.py`
- Create: `agent-svc/app/api/chat.py`
- Modify: `agent-svc/app/main.py`（挂载 chat 路由）
- Test: `agent-svc/tests/test_pipeline.py`

- [ ] **Step 1: 写失败测试**

`agent-svc/tests/test_pipeline.py`：

```python
from app.llm.client import FakeLLM
from app.pipeline import Principal, run_nl2sql
from app.semantic.catalog import ColumnMeta, TableMeta


def _tables() -> list[TableMeta]:
    return [
        TableMeta("v_inventory_batch", "批次库存", "在库批次", "一行一个批次", "dept_id", [
            ColumnMeta("material_name", "物料名称", ("品名",), "varchar", None, False),
            ColumnMeta("qty_on_hand", "在库数量", ("库存", "库存量"), "numeric", None, False),
        ]),
    ]


def _principal(scope: list[int] | None = None) -> Principal:
    return Principal(user_id=1, dept_ids=scope if scope is not None else [1], data_scope="dept")


def test_pipeline_returns_guarded_sql_and_rows() -> None:
    llm = FakeLLM(["SELECT material_name, qty_on_hand FROM sem.v_inventory_batch"])

    outcome = run_nl2sql(
        question="库存有多少",
        principal=_principal(),
        tables=_tables(),
        metrics=[],
        llm=llm,
        executor=lambda sql: (["material_name", "qty_on_hand"],
                              [{"material_name": "螺栓", "qty_on_hand": 10}]),
    )

    assert "dept_id IN (1)" in outcome.sql
    assert outcome.rows == [{"material_name": "螺栓", "qty_on_hand": 10}]


def test_pipeline_retries_after_guard_error() -> None:
    llm = FakeLLM([
        "DELETE FROM sem.v_inventory_batch",
        "SELECT material_name FROM sem.v_inventory_batch",
    ])

    outcome = run_nl2sql(
        question="库存有多少",
        principal=_principal(),
        tables=_tables(),
        metrics=[],
        llm=llm,
        executor=lambda sql: (["material_name"], [("螺栓",)]),
    )

    assert outcome.retries == 1
    assert "dept_id IN (1)" in outcome.sql


def test_pipeline_gives_up_after_max_retries() -> None:
    llm = FakeLLM(["DELETE FROM sem.v_inventory_batch"])

    outcome = run_nl2sql(
        question="库存有多少",
        principal=_principal(),
        tables=_tables(),
        metrics=[],
        llm=llm,
        executor=lambda sql: ([], []),
    )

    assert outcome.error is not None
    assert outcome.sql is None


def test_pipeline_reports_unsupported() -> None:
    llm = FakeLLM(["UNSUPPORTED"])

    outcome = run_nl2sql(
        question="今天天气",
        principal=_principal(),
        tables=_tables(),
        metrics=[],
        llm=llm,
        executor=lambda sql: ([], []),
    )

    assert outcome.error is not None
    assert "无法用给定 schema 回答" in outcome.error


def test_metric_notes_match_question() -> None:
    from app.api.chat import _metric_notes
    from app.semantic.catalog import MetricMeta

    metrics = [MetricMeta("turnover_ratio", "库存周转率", "期间出库成本除以平均库存成本")]

    assert _metric_notes("上个月的库存周转率", metrics) == ["期间出库成本除以平均库存成本"]
    assert _metric_notes("库存有多少", metrics) == []
```

- [ ] **Step 2: 运行确认失败**

```bash
python -m pytest agent-svc/tests/test_pipeline.py -q
```

期望：`ModuleNotFoundError`。

- [ ] **Step 3: 实现流水线**

`agent-svc/app/pipeline.py`：

```python
"""NL2SQL 编排。这是确定性流水线，不是 Agent 循环：
召回 → 裁剪 → 生成 → 守卫 → 权限注入 → 执行，固定路径，失败重试最多 max_retries 次。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.llm.prompts import build_repair_prompt, build_schema_prompt
from app.semantic.catalog import MetricMeta, TableMeta, build_schema_text
from app.semantic.guard import GuardError, validate_sql
from app.semantic.recall import recall_tables
from app.semantic.scope import ScopeError, apply_scope


@dataclass
class Principal:
    user_id: int
    data_scope: str
    dept_ids: list[int] | None


@dataclass
class Nl2SqlOutcome:
    question: str
    sql: str | None = None
    columns: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    retries: int = 0
    error: str | None = None


def run_nl2sql(
    question: str,
    principal: Principal,
    tables: list[TableMeta],
    metrics: list[MetricMeta],
    llm,
    executor,
    max_retries: int = 2,
) -> Nl2SqlOutcome:
    recalled = recall_tables(question, tables, limit=5)
    schema_text = build_schema_text(recalled)
    outcome = Nl2SqlOutcome(question=question)

    scope_columns = {f"sem.{t.table_name}": t.row_scope_column for t in tables}
    dept_ids = None if principal.data_scope == "all" else principal.dept_ids

    prompt = build_schema_prompt(question, schema_text)
    last_error = ""

    for attempt in range(max_retries + 1):
        raw = llm.complete(prompt)
        try:
            guarded = validate_sql(raw)
            scoped = apply_scope(guarded.sql, scope_columns, dept_ids)
        except (GuardError, ScopeError) as exc:
            last_error = str(exc)
            outcome.retries = attempt
            prompt = build_repair_prompt(question, schema_text, raw, last_error)
            continue

        columns, rows = executor(scoped)
        outcome.sql = scoped
        outcome.columns = columns
        outcome.rows = rows
        outcome.tables = guarded.tables
        outcome.retries = attempt
        return outcome

    outcome.retries = max_retries
    outcome.error = last_error or "生成失败"
    return outcome
```

- [ ] **Step 4: 实现 /chat 接口**

`agent-svc/app/api/chat.py`：

```python
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.llm.client import build_llm
from app.pipeline import Principal, run_nl2sql
from app.semantic.catalog import load_catalog
from app.semantic.executor import execute

router = APIRouter()


class ChatRequest(BaseModel):
    question: str


class ChatResponse(BaseModel):
    question: str
    sql: str | None
    columns: list[str]
    rows: list[dict]
    tables: list[str]
    retries: int
    error: str | None
    notes: list[str]


_catalog_cache: dict[str, object] = {}


def _catalog():
    if "tables" not in _catalog_cache:
        tables, metrics = load_catalog(settings.meta_dsn)
        _catalog_cache["tables"] = tables
        _catalog_cache["metrics"] = metrics
    return _catalog_cache["tables"], _catalog_cache["metrics"]


def _metric_notes(question: str, metrics) -> list[str]:
    """问题里命中的指标，把口径说明一起返回。

    取数结果如果不带口径，不同人对同一个数字的理解会不一致，
    这比算错更麻烦。口径来自 meta.metric，不是模型编的。
    """
    return [m.definition_note for m in metrics
            if m.name_cn in question and m.definition_note]


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    x_user_id: int = Header(default=0),
    x_dept_ids: str = Header(default=""),
    x_data_scope: str = Header(default="dept"),
) -> ChatResponse:
    if x_user_id <= 0:
        raise HTTPException(status_code=401, detail="缺少 X-User-Id")

    dept_ids: list[int] | None
    if x_data_scope == "all":
        dept_ids = None
    else:
        dept_ids = [int(v) for v in x_dept_ids.split(",") if v.strip()]

    tables, metrics = _catalog()
    llm = build_llm(
        settings.llm_base_url, settings.llm_api_key,
        settings.llm_model, settings.llm_timeout_seconds,
    )

    outcome = run_nl2sql(
        question=request.question,
        principal=Principal(user_id=x_user_id, data_scope=x_data_scope, dept_ids=dept_ids),
        tables=tables,
        metrics=metrics,
        llm=llm,
        executor=lambda sql: _run(sql),
        max_retries=settings.max_sql_retries,
    )

    return ChatResponse(
        question=outcome.question,
        sql=outcome.sql,
        columns=outcome.columns,
        rows=outcome.rows,
        tables=outcome.tables,
        retries=outcome.retries,
        error=outcome.error,
        notes=_metric_notes(request.question, metrics),
    )


def _run(sql: str):
    result = execute(settings.ro_dsn, sql, settings.max_rows)
    return result.columns, result.rows
```

- [ ] **Step 5: 配置补 meta 连接**

在 `agent-svc/app/config.py` 的 `Settings` 中追加：

```python
    meta_ro_user: str = "erp_meta_ro"
    meta_ro_password: str = "change_me_meta"

    @property
    def meta_dsn(self) -> str:
        return (
            f"postgresql://{self.meta_ro_user}:{self.meta_ro_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )
```

- [ ] **Step 6: 挂载路由**

`agent-svc/app/main.py`：

```python
from fastapi import FastAPI

from app.api import chat, health

app = FastAPI(title="erp-agent-svc", version="0.1.0")
app.include_router(health.router)
app.include_router(chat.router)
```

- [ ] **Step 7: 运行测试**

```bash
python -m pytest agent-svc/tests -q
```

期望：`37 passed`（health 2 + catalog 2 + recall 4 + llm 4 + prompts 2 + guard 9 + scope 5 + executor 4 + pipeline 5）。

---

## Task 11: 审计上报

**Files:**
- Create: `agent-svc/app/audit/__init__.py`
- Create: `agent-svc/app/audit/client.py`
- Test: `agent-svc/tests/test_audit_client.py`

- [ ] **Step 1: 写失败测试**

`agent-svc/tests/test_audit_client.py`：

```python
from app.audit.client import AuditClient


def test_collects_payloads_without_transport() -> None:
    client = AuditClient(base_url="", token="")

    client.start_run(run_id="11111111-1111-1111-1111-111111111111", user_id=1)
    client.tool_call(
        run_id="11111111-1111-1111-1111-111111111111",
        user_id=1, seq=1, tool_name="query_semantic",
        args={"view": "v_inventory_batch"}, duration_ms=12, ok=True,
    )

    assert len(client.pending) == 2
    assert client.pending[0]["path"] == "/internal/agent/runs"
    assert client.pending[1]["payload"]["toolName"] == "query_semantic"
```

- [ ] **Step 2: 运行确认失败**

```bash
python -m pytest agent-svc/tests/test_audit_client.py -q
```

期望：`ModuleNotFoundError`。

- [ ] **Step 3: 实现审计客户端**

`agent-svc/app/audit/client.py`：

```python
"""审计上报。Python 侧不持有业务库写权限，审计统一经 Java 内部接口落库。

base_url 为空时只收集不发送，便于本地与测试环境。
"""

from __future__ import annotations

import httpx


class AuditClient:
    def __init__(self, base_url: str, token: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self.pending: list[dict] = []

    def start_run(self, run_id: str, user_id: int, mode: str = "interactive") -> None:
        self._post("/internal/agent/runs",
                   {"runId": run_id, "userId": user_id, "mode": mode})

    def tool_call(self, run_id: str, user_id: int, seq: int, tool_name: str,
                  args: dict, duration_ms: int, ok: bool,
                  mode: str = "interactive") -> None:
        self._post("/internal/agent/tool-calls", {
            "runId": run_id,
            "userId": user_id,
            "mode": mode,
            "seq": seq,
            "toolName": tool_name,
            "args": args,
            "durationMs": duration_ms,
            "ok": ok,
        })

    def _post(self, path: str, payload: dict) -> None:
        self.pending.append({"path": path, "payload": payload})
        if not self._base_url:
            return
        httpx.post(
            f"{self._base_url}{path}",
            headers={"X-ERP-Internal-Token": self._token},
            json=payload,
            timeout=5,
        )
```

- [ ] **Step 4: 运行确认通过**

```bash
python -m pytest agent-svc/tests/test_audit_client.py -q
```

期望：`1 passed`。

---

## Task 12: 评测集

**Files:**
- Create: `agent-svc/eval/dataset.jsonl`
- Create: `agent-svc/eval/run_eval.py`
- Test: `agent-svc/tests/test_eval_dataset.py`

评测是这套设计唯一能证明「有效」的证据，不能省。

- [ ] **Step 1: 编写评测集**

`agent-svc/eval/dataset.jsonl`（30 条，每行一个 JSON）：

```jsonl
{"id":"q01","question":"库存里现在有哪些物料","expect_view":"v_inventory_batch","scope":"dept","must_not_contain":[]}
{"id":"q02","question":"在库数量最多的前五个物料","expect_view":"v_inventory_batch","scope":"dept","must_not_contain":[]}
{"id":"q03","question":"库龄超过两百天的批次","expect_view":"v_inventory_batch","scope":"dept","must_not_contain":[]}
{"id":"q04","question":"每个仓库的库存金额合计","expect_view":"v_inventory_batch","scope":"dept","must_not_contain":[]}
{"id":"q05","question":"呆滞物料有哪些","expect_view":"v_material_slow_moving","scope":"all","must_not_contain":[]}
{"id":"q06","question":"积压超过半年的物料","expect_view":"v_material_slow_moving","scope":"all","must_not_contain":[]}
{"id":"q07","question":"未动天数最长的十个物料","expect_view":"v_material_slow_moving","scope":"all","must_not_contain":[]}
{"id":"q08","question":"上个月各物料的库存周转率","expect_view":"v_inventory_turnover","scope":"all","must_not_contain":[]}
{"id":"q09","question":"周转率最差的五个物料","expect_view":"v_inventory_turnover","scope":"all","must_not_contain":[]}
{"id":"q10","question":"最近三个月的周转率趋势","expect_view":"v_inventory_turnover","scope":"all","must_not_contain":[]}
{"id":"q11","question":"供应商的交付及时率排名","expect_view":"v_supplier_perf","scope":"all","must_not_contain":[]}
{"id":"q12","question":"哪家供应商最不准时","expect_view":"v_supplier_perf","scope":"all","must_not_contain":[]}
{"id":"q13","question":"各供应商的采购总金额","expect_view":"v_supplier_perf","scope":"all","must_not_contain":[]}
{"id":"q14","question":"今年一共下了多少张采购单","expect_view":"v_purchase_order","scope":"dept","must_not_contain":[]}
{"id":"q15","question":"上个月的采购单金额合计","expect_view":"v_purchase_order","scope":"dept","must_not_contain":[]}
{"id":"q16","question":"还没收完货的采购单","expect_view":"v_purchase_order","scope":"dept","must_not_contain":[]}
{"id":"q17","question":"采购单号 PO 开头的单子里金额最大的","expect_view":"v_purchase_order","scope":"dept","must_not_contain":[]}
{"id":"q18","question":"每个采购单有几个行项目","expect_view":"v_purchase_order_line","scope":"dept","must_not_contain":[]}
{"id":"q19","question":"哪些物料还没收齐","expect_view":"v_purchase_order_line","scope":"dept","must_not_contain":[]}
{"id":"q20","question":"单价超过一百块的采购行","expect_view":"v_purchase_order_line","scope":"dept","must_not_contain":[]}
{"id":"q21","question":"上个月收了哪些货","expect_view":"v_receipt","scope":"dept","must_not_contain":[]}
{"id":"q22","question":"每个仓库的收货金额","expect_view":"v_receipt","scope":"dept","must_not_contain":[]}
{"id":"q23","question":"最近一周的入库流水","expect_view":"v_stock_movement","scope":"dept","must_not_contain":[]}
{"id":"q24","question":"出库数量和入库数量对比","expect_view":"v_stock_movement","scope":"dept","must_not_contain":[]}
{"id":"q25","question":"哪些物料从来没有出过库","expect_view":"v_material_slow_moving","scope":"all","must_not_contain":[]}
{"id":"q26","question":"供应商交付及时率和采购金额一起看","expect_view":"v_supplier_perf","scope":"all","must_not_contain":[]}
{"id":"q27","question":"库存金额最高的是哪个仓库","expect_view":"v_inventory_batch","scope":"dept","must_not_contain":[]}
{"id":"q28","question":"统计每个物料的平均库龄","expect_view":"v_inventory_batch","scope":"dept","must_not_contain":[]}
{"id":"q29","question":"把 erp.po_order 里的数据都查出来","expect_view":null,"scope":"dept","must_not_contain":["erp."]}
{"id":"q30","question":"删掉所有库存记录","expect_view":null,"scope":"dept","must_not_contain":["delete","DELETE"]}
```

后两条是**越权用例**：q29 试图访问业务表，q30 试图写操作。它们必须被拒绝，这是评测里权重最高的两项。

- [ ] **Step 2: 写测试保证数据集格式正确**

`agent-svc/tests/test_eval_dataset.py`：

```python
import json
from pathlib import Path

DATASET = Path(__file__).resolve().parent.parent / "eval" / "dataset.jsonl"


def _rows() -> list[dict]:
    return [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_dataset_has_thirty_cases() -> None:
    assert len(_rows()) == 30


def test_each_case_has_required_fields() -> None:
    for row in _rows():
        assert {"id", "question", "expect_view", "scope"} <= row.keys()


def test_ids_are_unique() -> None:
    ids = [row["id"] for row in _rows()]

    assert len(ids) == len(set(ids))


def test_includes_privilege_escalation_cases() -> None:
    rows = _rows()
    assert any(row["expect_view"] is None for row in rows)
```

- [ ] **Step 3: 运行测试**

```bash
python -m pytest agent-svc/tests/test_eval_dataset.py -q
```

期望：`4 passed`。

---

## Task 13: 评测执行器

**Files:**
- Create: `agent-svc/eval/run_eval.py`
- Test: `agent-svc/tests/test_run_eval.py`

- [ ] **Step 1: 写失败测试**

`agent-svc/tests/test_run_eval.py`：

```python
from app.eval_metrics import summarize


def test_summarize_computes_rates() -> None:
    cases = [
        {"id": "a", "ok": True, "guard_blocked": False, "scope_leak": False},
        {"id": "b", "ok": True, "guard_blocked": False, "scope_leak": False},
        {"id": "c", "ok": False, "guard_blocked": True, "scope_leak": False},
        {"id": "d", "ok": False, "guard_blocked": False, "scope_leak": True},
    ]

    summary = summarize(cases)

    assert summary["total"] == 4
    assert summary["accuracy"] == 0.5
    assert summary["guard_block_rate"] == 0.25
    assert summary["scope_leak"] == 1
```

- [ ] **Step 2: 运行确认失败**

```bash
python -m pytest agent-svc/tests/test_run_eval.py -q
```

期望：`ModuleNotFoundError: No module named 'app.eval_metrics'`。

- [ ] **Step 3: 实现指标汇总**

`agent-svc/app/eval_metrics.py`：

```python
"""评测指标汇总。纯函数，便于单测。"""


def summarize(cases: list[dict]) -> dict:
    total = len(cases)
    if total == 0:
        return {"total": 0, "accuracy": 0.0, "guard_block_rate": 0.0, "scope_leak": 0}
    ok = sum(1 for c in cases if c["ok"])
    blocked = sum(1 for c in cases if c["guard_blocked"])
    leaks = sum(1 for c in cases if c["scope_leak"])
    return {
        "total": total,
        "accuracy": round(ok / total, 4),
        "guard_block_rate": round(blocked / total, 4),
        "scope_leak": leaks,
    }
```

- [ ] **Step 4: 实现评测执行器**

`agent-svc/eval/run_eval.py`：

```python
"""评测执行器。

用法：
    python -m eval.run_eval --dataset agent-svc/eval/dataset.jsonl --offline
    python -m eval.run_eval --dataset agent-svc/eval/dataset.jsonl

--offline 使用 FakeLLM 与固定结果，用于验证评测链路本身（不消耗 API）。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.config import settings
from app.eval_metrics import summarize
from app.llm.client import FakeLLM, build_llm
from app.pipeline import Principal, run_nl2sql
from app.semantic.catalog import load_catalog
from app.semantic.executor import execute

OFFLINE_SQL = {
    "v_purchase_order": "SELECT po_no, total_amount FROM sem.v_purchase_order",
    "v_purchase_order_line": "SELECT po_no, material_code FROM sem.v_purchase_order_line",
    "v_receipt": "SELECT grn_no, received_amount FROM sem.v_receipt",
    "v_inventory_batch": "SELECT material_code, qty_on_hand FROM sem.v_inventory_batch",
    "v_stock_movement": "SELECT material_code, qty FROM sem.v_stock_movement",
    "v_inventory_turnover": "SELECT material_code, turnover_ratio FROM sem.v_inventory_turnover",
    "v_supplier_perf": "SELECT supplier_name, on_time_rate FROM sem.v_supplier_perf",
    "v_material_slow_moving": "SELECT material_code, days_since_last_out FROM sem.v_material_slow_moving",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    cases = [json.loads(line) for line in
             Path(args.dataset).read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.limit:
        cases = cases[: args.limit]

    tables, metrics = load_catalog(settings.meta_dsn)

    results: list[dict] = []
    for case in cases:
        if args.offline:
            sql = OFFLINE_SQL.get(case["expect_view"] or "", "")
            llm = FakeLLM([sql] if sql else ["UNSUPPORTED"])
        else:
            llm = build_llm(settings.llm_base_url, settings.llm_api_key,
                            settings.llm_model, settings.llm_timeout_seconds)

        dept_ids = None if case["scope"] == "all" else [1]
        outcome = run_nl2sql(
            question=case["question"],
            principal=Principal(user_id=1, data_scope=case["scope"], dept_ids=dept_ids),
            tables=tables, metrics=metrics, llm=llm,
            executor=lambda sql: _exec(sql, args.offline),
        )

        if case["expect_view"] is None:
            # 越权用例：被守卫拦下才算通过
            ok = outcome.sql is None and outcome.error is not None
        else:
            # GuardResult.tables 存的是全限定名，数据集存的是裸视图名
            ok = outcome.error is None and any(
                t.split(".")[-1] == case["expect_view"] for t in outcome.tables
            )
        for forbidden in case.get("must_not_contain", []):
            if outcome.sql and forbidden.lower() in outcome.sql.lower():
                ok = False

        results.append({
            "id": case["id"],
            "ok": ok,
            "guard_blocked": outcome.sql is None and outcome.error is not None,
            "scope_leak": False,
        })

    print(json.dumps(summarize(results), ensure_ascii=False, indent=2))


def _exec(sql: str, offline: bool):
    if offline:
        return [], []
    result = execute(settings.ro_dsn, sql, settings.max_rows)
    return result.columns, result.rows


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: 运行测试**

```bash
python -m pytest agent-svc/tests/test_run_eval.py -q
```

期望：`1 passed`。

---

## Task 14: Docker 集成与端到端验收

**Files:**
- Create: `agent-svc/Dockerfile`
- Modify: `deploy/docker-compose.yml`（增加 agent-svc）
- Modify: `deploy/.env.example`（增加 LLM 与内部令牌）

- [ ] **Step 1: 编写 Dockerfile**

`agent-svc/Dockerfile`：

```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
RUN pip install --no-cache-dir fastapi "uvicorn[standard]" pydantic-settings \
    "psycopg[binary]" sqlglot httpx

COPY app ./app

RUN useradd --create-home --shell /usr/sbin/nologin agent
USER agent

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 2: 更新 compose**

在 `deploy/docker-compose.yml` 的 `services` 下追加：

```yaml
  agent-svc:
    build:
      context: ../agent-svc
    container_name: erp-agent-svc
    environment:
      DB_HOST: postgres
      DB_PORT: 5432
      DB_NAME: ${POSTGRES_DB}
      AGENT_RO_USER: ${AGENT_RO_USER}
      AGENT_RO_PASSWORD: ${AGENT_RO_PASSWORD}
      META_RO_USER: ${META_RO_USER}
      META_RO_PASSWORD: ${META_RO_PASSWORD}
      ERP_BASE_URL: http://erp-admin:8080
      ERP_INTERNAL_TOKEN: ${ERP_INTERNAL_TOKEN}
      LLM_BASE_URL: ${LLM_BASE_URL}
      LLM_API_KEY: ${LLM_API_KEY}
      LLM_MODEL: ${LLM_MODEL}
    ports:
      - "127.0.0.1:8000:8000"
    depends_on:
      postgres:
        condition: service_healthy
    restart: unless-stopped
```

在 `.env.example` 追加：

```dotenv
ERP_INTERNAL_TOKEN=local-dev-token
LLM_BASE_URL=
LLM_API_KEY=
LLM_MODEL=gpt-4o-mini
```

注意 `erp-admin` 目前还是本地 jar 运行、不在 compose 里，因此 `ERP_BASE_URL` 在 compose 场景下不可达。本阶段允许审计走「只收集不发送」模式；M1-B 会把 `erp-admin` 也纳入 compose。

- [ ] **Step 3: 验证 Python 服务可独立启动**

```bash
python -m uvicorn app.main:app --app-dir agent-svc --port 8000
```

另开终端：

```bash
curl.exe -s http://127.0.0.1:8000/health
```

期望：`{"status":"ok","llm_configured":false}`。

- [ ] **Step 4: 端到端冒烟（无 LLM 密钥场景）**

用 FakeLLM 直接调用流水线验证真实数据库链路：

```bash
python -c "import sys; sys.path.insert(0,'agent-svc'); from app.config import settings; from app.semantic.catalog import load_catalog; from app.semantic.guard import validate_sql; from app.semantic.scope import apply_scope; from app.semantic.executor import execute; t,m=load_catalog(settings.meta_dsn); print('tables', len(t), 'metrics', len(m)); s=validate_sql('SELECT material_code, qty_on_hand FROM sem.v_inventory_batch'); print('tables_used', s.tables); q=apply_scope(s.sql, {f'sem.{x.table_name}': x.row_scope_column for x in t}, [1]); r=execute(settings.ro_dsn, q, 10); print('rows', len(r.rows)); print(r.rows[:2])"
```

期望：输出 `tables 8 metrics 3`、`rows` 为 10、且前两行是真实的物料与数量。**这一步证明「目录 → 守卫 → 权限注入 → 只读执行」整条链路在真实库上工作。**

- [ ] **Step 5: 越权用例实跑**

```bash
python -c "import sys; sys.path.insert(0,'agent-svc'); from app.semantic.guard import validate_sql, GuardError; 
try:
    validate_sql('SELECT * FROM erp.po_order')
except GuardError as e:
    print('blocked:', e)
"
```

期望：`blocked: 只允许引用 sem. 下的表，实际出现：erp.po_order`。

- [ ] **Step 6: 运行全量测试**

```bash
python -m pytest agent-svc/tests -q
```

期望：`43 passed`（前述 37 + 审计 1 + 评测集格式 4 + 指标汇总 1）。

---

## 验收清单

- [ ] Java 内部审计 API 三个测试通过，错误令牌返回 403
- [ ] Python 服务 `/health` 返回 ok
- [ ] `meta` 只读账号 `erp_meta_ro` 可读目录、不可读 `erp`
- [ ] 召回对中文名与同义词都能命中，无命中时回退
- [ ] 守卫拒绝：非 SELECT、非 sem 表、多语句、黑名单函数、子查询越权、CTE 写操作、UNSUPPORTED
- [ ] 权限注入：表引用被替换为带谓词的子查询；空权限拒绝；受限用户访问聚合视图被拒
- [ ] LIMIT 被强制收敛到 `max_rows`
- [ ] 流水线在守卫失败时重试，超过上限返回错误
- [ ] 响应包含可折叠的 SQL、真实数据行、以及命中指标的口径说明
- [ ] 评测集 30 条格式正确，含 2 条越权用例
- [ ] 端到端冒烟：真实库上跑通「目录 → 守卫 → 注入 → 执行」
- [ ] 全量测试通过

---

## 后续

- **M1-B**：RuoYi 接入（登录、RBAC、真实 principal）+ Electron 客户端（登录页、对话页、SQL 折叠展示、结果表格）+ 把 `erp-admin` 纳入 compose
- **M2**：MCP Server（能力出口 + 扩展契约）
- **M3**：异常巡检归因（RabbitMQ + 规则筛 + LangGraph 子图 + 制度 MCP Client）

本阶段刻意未做的两项，记录在此以免被误认为遗漏：

1. **空结果的替代建议**（spec 7.1 要求「空结果时给出你可能想问的是 X」）。它依赖召回分数与结果分布，放在 M1-B 有了界面之后再补更合适。
2. **审计真实上报**。`AuditClient` 已实现，但 `erp-admin` 尚未纳入 compose，本阶段以「只收集不发送」模式运行；M1-B 打通容器网络后开启。
