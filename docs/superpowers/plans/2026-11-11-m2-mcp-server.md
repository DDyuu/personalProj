# M2：MCP Server 实现任务

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development。逐任务执行，每个任务后核对测试输出。
> 对应 spec：`docs/superpowers/specs/2026-11-11-m2-mcp-server.md`

**Goal:** 在 `agent-svc` 内暴露标准 MCP Server（4 tools + 5 resources），复用既有语义层、权限注入与审计，不开旁路。

**Architecture:** FastMCP 挂载在 FastAPI `/mcp`；MCP 专用 API Key 交给 Java 换取 principal；READ 走 `guard → scope → execute`，DRAFT 只写 `erp.agent_action`。

**Tech Stack:** Python 3.12 / FastAPI / mcp SDK / httpx / psycopg / sqlglot；Java 17 / Spring Boot 3.3.5 / JdbcTemplate / pgcrypto。

---

## Task 1: API Key 表与 Java 换取接口

**Files:**
- Create: `deploy/initdb/16_api_key.sql`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/security/ApiKeyMapper.java`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/security/McpPrincipalController.java`
- Test: `erp/erp-admin/src/test/java/com/erp/admin/security/McpPrincipalControllerTest.java`

- [ ] **Step 1: 建表与预置演示 Key**

创建 `deploy/initdb/16_api_key.sql`：

```sql
-- MCP 专用 API Key。只存 SHA-256 摘要，明文仅出现在本文件的演示数据里。
CREATE TABLE IF NOT EXISTS erp.sys_api_key (
    id           bigserial PRIMARY KEY,
    user_id      bigint      NOT NULL REFERENCES erp.sys_user (user_id),
    name         varchar(64) NOT NULL,
    key_hash     char(64)    NOT NULL UNIQUE,
    status       char(1)     NOT NULL DEFAULT '0',
    created_at   timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz
);

COMMENT ON COLUMN erp.sys_api_key.status IS '0 正常，1 吊销';

INSERT INTO erp.sys_api_key (user_id, name, key_hash)
VALUES
    (1, 'demo-admin', encode(digest('erp_demo_admin_key_0001', 'sha256'), 'hex')),
    (2, 'demo-buyer', encode(digest('erp_demo_buyer_key_0001', 'sha256'), 'hex'))
ON CONFLICT (key_hash) DO NOTHING;
```

- [ ] **Step 2: 写 Key 查询仓库**

创建 `ApiKeyMapper.java`：

```java
package com.erp.admin.security;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Map;

@Repository
public class ApiKeyMapper {

    private final JdbcTemplate jdbc;

    public ApiKeyMapper(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public Map<String, Object> findActiveByHash(String keyHash) {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT k.user_id, u.user_name, u.nick_name, u.dept_id "
                        + "FROM erp.sys_api_key k "
                        + "JOIN erp.sys_user u ON u.user_id = k.user_id "
                        + "WHERE k.key_hash = ? AND k.status = '0' "
                        + "AND u.status = '0' AND u.del_flag = '0'",
                keyHash);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public void touch(String keyHash) {
        jdbc.update("UPDATE erp.sys_api_key SET last_used_at = now() WHERE key_hash = ?", keyHash);
    }
}
```

- [ ] **Step 3: 写 Key 换 principal 接口**

创建 `McpPrincipalController.java`：

```java
package com.erp.admin.security;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;

/**
 * MCP 侧凭证裁判。Python 不持有凭证表读权限，
 * 只把 Key 交过来换 principal，权限判定继续复用 DataScopeResolver。
 */
@RestController
@RequestMapping("/internal/agent")
public class McpPrincipalController {

    private final ApiKeyMapper apiKeyMapper;
    private final DataScopeResolver resolver;
    private final String internalToken;

    public McpPrincipalController(ApiKeyMapper apiKeyMapper,
                                  DataScopeResolver resolver,
                                  @Value("${erp.internal-token}") String internalToken) {
        this.apiKeyMapper = apiKeyMapper;
        this.resolver = resolver;
        this.internalToken = internalToken;
    }

    public record ExchangeRequest(String apiKey) {
    }

    public record PrincipalResponse(Long userId, String userName, List<Long> deptIds,
                                    String dataScope) {
    }

    @PostMapping("/mcp-principal")
    public PrincipalResponse exchange(@RequestHeader("X-ERP-Internal-Token") String token,
                                      @RequestBody ExchangeRequest request) {
        if (!internalToken.equals(token)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "invalid internal token");
        }
        if (request.apiKey() == null || request.apiKey().isBlank()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "缺少 API Key");
        }

        String keyHash = sha256Hex(request.apiKey().trim());
        Map<String, Object> row = apiKeyMapper.findActiveByHash(keyHash);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "API Key 无效");
        }
        apiKeyMapper.touch(keyHash);

        Long userId = ((Number) row.get("user_id")).longValue();
        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        LoginUser user = resolver.resolve(userId,
                String.valueOf(row.get("user_name")),
                String.valueOf(row.get("nick_name")), deptId);
        return new PrincipalResponse(user.userId(), user.userName(), user.deptIds(),
                user.dataScope());
    }

    static String sha256Hex(String raw) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                    .digest(raw.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 不可用", e);
        }
    }
}
```

- [ ] **Step 4: 写测试**

创建 `McpPrincipalControllerTest.java`：

```java
package com.erp.admin.security;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = McpPrincipalController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class})
@TestPropertySource(properties = "erp.internal-token=test-token")
class McpPrincipalControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private JwtService jwtService;

    @MockBean
    private ApiKeyMapper apiKeyMapper;

    @MockBean
    private DataScopeResolver dataScopeResolver;

    @Test
    void rejectsInvalidInternalToken() throws Exception {
        mockMvc.perform(post("/internal/agent/mcp-principal")
                        .header("X-ERP-Internal-Token", "wrong")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"apiKey\":\"erp_demo_buyer_key_0001\"}"))
                .andExpect(status().isForbidden());

        verify(apiKeyMapper, never()).findActiveByHash(anyString());
    }

    @Test
    void rejectsUnknownKey() throws Exception {
        when(apiKeyMapper.findActiveByHash(anyString())).thenReturn(null);

        mockMvc.perform(post("/internal/agent/mcp-principal")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"apiKey\":\"erp_not_exist\"}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void returnsResolvedPrincipal() throws Exception {
        when(apiKeyMapper.findActiveByHash(anyString())).thenReturn(Map.of(
                "user_id", 2L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(eq(2L), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(2L, "buyer", "采购员", 2L, List.of(1L, 2L), "dept"));

        mockMvc.perform(post("/internal/agent/mcp-principal")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"apiKey\":\"erp_demo_buyer_key_0001\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.userId").value(2))
                .andExpect(jsonPath("$.dataScope").value("dept"))
                .andExpect(jsonPath("$.deptIds[0]").value(1))
                .andExpect(jsonPath("$.deptIds[1]").value(2));
    }
}
```

- [ ] **Step 5: 跑测试**

```powershell
cd erp
mvn -q clean test
```

期望：`BUILD SUCCESS`，新增 3 条通过。

---

## Task 2: Java 审计只读接口与 DRAFT 动作接口

**Files:**
- Modify: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditRepository.java`
- Modify: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/JdbcAgentAuditRepository.java`
- Modify: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditService.java`
- Modify: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentAuditController.java`
- Create: `erp/erp-agent-gateway/src/main/java/com/erp/agent/audit/AgentActionController.java`
- Test: `erp/erp-agent-gateway/src/test/java/com/erp/agent/audit/AgentActionControllerTest.java`

- [ ] **Step 1: 扩展仓库接口**

`AgentAuditRepository.java` 改为：

```java
package com.erp.agent.audit;

import java.util.List;
import java.util.Map;
import java.util.UUID;

public interface AgentAuditRepository {

    void insertRun(UUID runId, Long userId, String mode);

    void insertToolCall(ToolCallRecord record);

    long insertAction(UUID runId, String actionType, String payloadJson);

    List<Map<String, Object>> findRuns(Long userId, int limit);
}
```

- [ ] **Step 2: 实现两个新方法**

在 `JdbcAgentAuditRepository` 末尾追加（并补 import `java.util.List`、`java.util.Map`）：

```java
    @Override
    public long insertAction(UUID runId, String actionType, String payloadJson) {
        Long id = jdbc.queryForObject("""
                INSERT INTO erp.agent_action (run_id, action_type, payload, status)
                VALUES (?::uuid, ?, ?::jsonb, 'pending')
                RETURNING id
                """, Long.class, runId.toString(), actionType, payloadJson);
        return id == null ? 0L : id;
    }

    @Override
    public List<Map<String, Object>> findRuns(Long userId, int limit) {
        return jdbc.queryForList("""
                SELECT run_id, user_id, mode, intent, status, started_at, ended_at
                FROM erp.agent_run
                WHERE user_id = ?
                ORDER BY started_at DESC
                LIMIT ?
                """, userId, limit);
    }
```

- [ ] **Step 3: 服务层透出 findRuns**

在 `AgentAuditService` 的 `resolveRisk` 之后追加：

```java
    public java.util.List<java.util.Map<String, Object>> findRuns(Long userId, int limit) {
        return repository.findRuns(userId, limit);
    }
```

- [ ] **Step 4: 审计控制器加只读接口**

在 `AgentAuditController` 内追加（补 import `GetMapping`、`RequestParam`、`java.util.List`、`java.util.Map`）：

```java
    @GetMapping("/runs")
    public List<Map<String, Object>> runs(@RequestHeader("X-ERP-Internal-Token") String token,
                                          @RequestParam Long userId,
                                          @RequestParam(defaultValue = "20") int limit) {
        requireToken(token);
        return auditService.findRuns(userId, Math.min(limit, 100));
    }
```

- [ ] **Step 5: 新增待确认动作接口**

创建 `AgentActionController.java`：

```java
package com.erp.agent.audit;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.Map;
import java.util.UUID;

/**
 * DRAFT 级动作入口。只写 erp.agent_action 的 pending 记录，
 * 绝不触碰业务表：审批与真正落库必须由人触发 Java 的正式接口。
 */
@RestController
@RequestMapping("/internal/agent")
public class AgentActionController {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    private final AgentAuditRepository repository;
    private final String internalToken;

    public AgentActionController(AgentAuditRepository repository,
                                 @Value("${erp.internal-token}") String internalToken) {
        this.repository = repository;
        this.internalToken = internalToken;
    }

    public record ActionRequest(UUID runId, String actionType, Map<String, Object> payload) {
    }

    public record ActionResponse(long id) {
    }

    @PostMapping("/actions")
    public ActionResponse create(@RequestHeader("X-ERP-Internal-Token") String token,
                                 @RequestBody ActionRequest request) {
        requireToken(token);
        long id = repository.insertAction(
                request.runId(), request.actionType(), toJson(request.payload()));
        return new ActionResponse(id);
    }

    private void requireToken(String token) {
        if (!internalToken.equals(token)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "invalid internal token");
        }
    }

    private String toJson(Map<String, Object> payload) {
        try {
            return MAPPER.writeValueAsString(payload == null ? Map.of() : payload);
        } catch (JsonProcessingException e) {
            throw new IllegalArgumentException("payload 无法序列化", e);
        }
    }
}
```

- [ ] **Step 6: 写控制器测试**

创建 `AgentActionControllerTest.java`：

```java
package com.erp.agent.audit;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = AgentActionController.class)
@TestPropertySource(properties = "erp.internal-token=test-token")
class AgentActionControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private AgentAuditRepository repository;

    @SpringBootApplication
    static class TestConfiguration {
    }

    private static final String BODY = "{\"runId\":\"11111111-1111-1111-1111-111111111111\","
            + "\"actionType\":\"create_receipt_draft\",\"payload\":{\"po_no\":\"PO-1\"}}";

    @Test
    void rejectsInvalidToken() throws Exception {
        mockMvc.perform(post("/internal/agent/actions")
                        .header("X-ERP-Internal-Token", "wrong")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isForbidden());

        verify(repository, never()).insertAction(any(), anyString(), anyString());
    }

    @Test
    void insertsPendingAction() throws Exception {
        when(repository.insertAction(any(), eq("create_receipt_draft"), anyString())).thenReturn(42L);

        mockMvc.perform(post("/internal/agent/actions")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(BODY))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value(42));

        verify(repository).insertAction(any(), eq("create_receipt_draft"), contains("PO-1"));
    }
}
```

- [ ] **Step 7: 跑测试**

```powershell
cd erp
mvn -q clean test
```

期望：`BUILD SUCCESS`，累计新增 5 条通过。

---

## Task 3: Python 依赖与配置

**Files:**
- Modify: `agent-svc/pyproject.toml`
- Modify: `agent-svc/Dockerfile`
- Modify: `agent-svc/app/config.py`
- Modify: `agent-svc/app/semantic/catalog.py`

- [ ] **Step 1: 加依赖**

`pyproject.toml` 的 `dependencies` 改为：

```toml
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.30",
    "pydantic-settings>=2.4",
    "psycopg[binary]>=3.1",
    "sqlglot>=25.0",
    "httpx>=0.27",
    "mcp>=1.9,<2",
]
```

- [ ] **Step 2: Dockerfile 同步**

把 `RUN pip install ...` 一行改为：

```dockerfile
RUN pip install --no-cache-dir fastapi "uvicorn[standard]" pydantic-settings \
    "psycopg[binary]" sqlglot httpx "mcp>=1.9,<2"
```

- [ ] **Step 3: 加配置项**

在 `app/config.py` 的 `erp_internal_token` 之后插入：

```python
    principal_cache_seconds: int = 60
```

- [ ] **Step 4: catalog 加共享缓存**

在 `app/semantic/catalog.py` 末尾追加：

```python
_cached_catalog: tuple[list[TableMeta], list[MetricMeta]] | None = None


def cached_catalog(dsn: str) -> tuple[list[TableMeta], list[MetricMeta]]:
    """进程内缓存元数据目录。MCP 与 /chat 共用，避免每次请求都打 meta schema。"""
    global _cached_catalog
    if _cached_catalog is None:
        _cached_catalog = load_catalog(dsn)
    return _cached_catalog
```

- [ ] **Step 5: 安装并跑现有测试**

```powershell
cd agent-svc
pip install -e ".[dev]"
python -m pytest -q
```

期望：47 passed。

---

## Task 4: API Key 身份解析与 Bearer 中间件

**Files:**
- Create: `agent-svc/app/mcp/__init__.py`
- Create: `agent-svc/app/mcp/principal.py`
- Create: `agent-svc/app/mcp/auth.py`
- Test: `agent-svc/tests/test_mcp_principal.py`

- [ ] **Step 1: 写失败测试**

`tests/test_mcp_principal.py`：

```python
import pytest

from app.mcp import principal as p


class _Resp:
    def __init__(self, status_code: int = 200) -> None:
        self.status_code = status_code

    def json(self) -> dict:
        return {"userId": 2, "userName": "buyer", "deptIds": [1, 2], "dataScope": "dept"}


class _Client:
    def __init__(self, resp: _Resp | None = None) -> None:
        self.resp = resp or _Resp()
        self.calls: list[dict] = []

    def post(self, url, json=None, headers=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        return self.resp


def test_rejects_empty_key() -> None:
    with pytest.raises(p.AuthError, match="缺少 API Key"):
        p.resolve_principal("", http=_Client())


def test_rejects_invalid_key() -> None:
    with pytest.raises(p.AuthError, match="无效"):
        p.resolve_principal("erp_not_exist", http=_Client(_Resp(status_code=401)))


def test_resolves_and_caches() -> None:
    p._cache.clear()
    client = _Client()

    first = p.resolve_principal("erp_demo_buyer_key_0001", http=client)
    second = p.resolve_principal("erp_demo_buyer_key_0001", http=client)

    assert first.user_id == 2
    assert first.dept_ids == [1, 2]
    assert first.data_scope == "dept"
    assert second is first
    assert len(client.calls) == 1
    assert client.calls[0]["url"].endswith("/internal/agent/mcp-principal")
    assert client.calls[0]["json"] == {"apiKey": "erp_demo_buyer_key_0001"}


def test_fails_closed_when_java_unavailable() -> None:
    p._cache.clear()

    with pytest.raises(p.AuthError, match="权限解析失败"):
        p.resolve_principal("erp_demo_admin_key_0001", http=_Client(_Resp(status_code=500)))


def test_extracts_bearer_and_header_key() -> None:
    assert p.extract_key("Bearer erp_x", "") == "erp_x"
    assert p.extract_key("", "erp_y") == "erp_y"
    assert p.extract_key("Bearer erp_x", "erp_y") == "erp_y"
    assert p.extract_key("Basic abc", "") == ""
```

- [ ] **Step 2: 确认失败**

```powershell
cd agent-svc
python -m pytest tests/test_mcp_principal.py -q
```

期望：`ModuleNotFoundError: No module named 'app.mcp'`。

- [ ] **Step 3: 实现 principal**

`app/mcp/__init__.py` 留空。

`app/mcp/principal.py`：

```python
"""MCP 身份解析。

MCP 用专用 API Key，不借用登录 JWT：
  - Key 只在 Java 侧存 SHA-256 摘要，Python 不持凭证表读权限；
  - Python 把 Key 交给 Java 内部接口换 principal，权限判定仍然只有一份实现。
"""

from __future__ import annotations

import hashlib
import time
from contextvars import ContextVar, Token
from dataclasses import dataclass

import httpx

from app.config import settings


@dataclass(frozen=True)
class Principal:
    user_id: int
    user_name: str
    dept_ids: list[int] | None
    data_scope: str


class AuthError(Exception):
    pass


_current: ContextVar[Principal | None] = ContextVar("mcp_principal", default=None)
_cache: dict[str, tuple[float, Principal]] = {}


def extract_key(authorization: str, header_key: str) -> str:
    if header_key.strip():
        return header_key.strip()
    raw = (authorization or "").strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip()
    return ""


def fingerprint(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def resolve_principal(api_key: str, http: httpx.Client | None = None) -> Principal:
    if not api_key:
        raise AuthError("缺少 API Key")

    cache_key = fingerprint(api_key)
    now = time.monotonic()
    hit = _cache.get(cache_key)
    if hit and hit[0] > now:
        return hit[1]

    client = http or httpx.Client(timeout=5)
    try:
        resp = client.post(
            f"{settings.erp_base_url}/internal/agent/mcp-principal",
            json={"apiKey": api_key},
            headers={"X-ERP-Internal-Token": settings.erp_internal_token},
        )
    finally:
        if http is None:
            client.close()

    if resp.status_code == 401:
        raise AuthError("API Key 无效")
    if resp.status_code != 200:
        raise AuthError("权限解析失败")

    data = resp.json()
    principal = Principal(
        user_id=int(data["userId"]),
        user_name=str(data.get("userName") or ""),
        dept_ids=data.get("deptIds"),
        data_scope=data.get("dataScope") or "dept",
    )
    _cache[cache_key] = (now + settings.principal_cache_seconds, principal)
    return principal


def set_current(principal: Principal) -> Token:
    return _current.set(principal)


def reset_current(token: Token) -> None:
    _current.reset(token)


def current_principal() -> Principal:
    principal = _current.get()
    if principal is None:
        raise AuthError("缺少调用者身份")
    return principal
```

- [ ] **Step 4: 实现中间件**

`app/mcp/auth.py`：

```python
"""MCP 的 API Key 认证。

MCP 客户端没有 Cookie/Session，用 Authorization: Bearer <api key>，
也接受 X-ERP-Api-Key。中间件负责 401，业务工具只管从 contextvar 取 principal。
"""

from __future__ import annotations

import json

from app.mcp.principal import (
    AuthError,
    extract_key,
    reset_current,
    resolve_principal,
    set_current,
)


class PrincipalAuthMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        api_key = extract_key(headers.get("authorization", ""),
                              headers.get("x-erp-api-key", ""))
        if not api_key:
            await _reject(send, 401, "缺少 API Key")
            return

        try:
            principal = resolve_principal(api_key)
        except AuthError as exc:
            await _reject(send, 401, str(exc))
            return

        token = set_current(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_current(token)


async def _reject(send, status: int, message: str) -> None:
    body = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": [
            (b"content-type", b"application/json; charset=utf-8"),
            (b"content-length", str(len(body)).encode()),
        ],
    })
    await send({"type": "http.response.body", "body": body})
```

- [ ] **Step 5: 跑测试**

```powershell
cd agent-svc
python -m pytest tests/test_mcp_principal.py -q
```

期望：5 passed。

---

## Task 5: 结构化语义查询构建器

**Files:**
- Create: `agent-svc/app/mcp/query.py`
- Test: `agent-svc/tests/test_mcp_query.py`

- [ ] **Step 1: 写失败测试**

`tests/test_mcp_query.py`：

```python
import pytest

from app.mcp.query import QueryBuildError, build_semantic_query
from app.semantic.catalog import ColumnMeta, TableMeta


def _tables() -> list[TableMeta]:
    return [
        TableMeta("v_inventory_batch", "批次库存", "当前在库批次", "一行一个批次", "dept_id", [
            ColumnMeta("material_code", "物料编码", (), "varchar", None, False),
            ColumnMeta("qty_on_hand", "在库数量", (), "numeric", None, False),
            ColumnMeta("amount", "库存金额", (), "numeric", "元", True),
        ]),
        TableMeta("v_supplier_perf", "供应商表现", None, None, None, [
            ColumnMeta("supplier_name", "供应商名称", (), "varchar", None, False),
        ]),
    ]


def test_defaults_to_non_sensitive_columns() -> None:
    sql = build_semantic_query("v_inventory_batch", [], None, None, 10, _tables())

    assert "amount" not in sql
    assert "qty_on_hand" in sql
    assert "sem.v_inventory_batch" in sql


def test_rejects_sensitive_column() -> None:
    with pytest.raises(QueryBuildError, match="敏感列"):
        build_semantic_query("v_inventory_batch", [], ["amount"], None, 10, _tables())


def test_rejects_sensitive_filter_column() -> None:
    with pytest.raises(QueryBuildError, match="敏感列"):
        build_semantic_query(
            "v_inventory_batch",
            [{"column": "amount", "op": ">", "value": 1}],
            None, None, 10, _tables())


def test_rejects_unknown_view() -> None:
    with pytest.raises(QueryBuildError, match="未知视图"):
        build_semantic_query("po_order", [], None, None, 10, _tables())


def test_rejects_unknown_column() -> None:
    with pytest.raises(QueryBuildError, match="不存在列"):
        build_semantic_query("v_inventory_batch", [], ["nope"], None, 10, _tables())


def test_rejects_unknown_operator() -> None:
    with pytest.raises(QueryBuildError, match="操作符"):
        build_semantic_query(
            "v_inventory_batch",
            [{"column": "qty_on_hand", "op": "or 1=1", "value": 1}],
            None, None, 10, _tables())


def test_clamps_limit() -> None:
    sql = build_semantic_query("v_inventory_batch", [], None, None, 99999, _tables(), 1000)

    assert "LIMIT 1000" in sql.upper()


def test_builds_in_filter_with_quoted_values() -> None:
    sql = build_semantic_query(
        "v_inventory_batch",
        [{"column": "material_code", "op": "in", "value": ["M-01", "M-02"]}],
        ["material_code"], None, 5, _tables())

    assert "IN (" in sql.upper()
    assert "'M-01'" in sql


def test_rejects_sensitive_order_by() -> None:
    with pytest.raises(QueryBuildError, match="敏感列"):
        build_semantic_query("v_inventory_batch", [], None, "amount", 10, _tables())
```

- [ ] **Step 2: 确认失败**

```powershell
cd agent-svc
python -m pytest tests/test_mcp_query.py -q
```

期望：`ModuleNotFoundError: No module named 'app.mcp.query'`。

- [ ] **Step 3: 实现构建器**

`app/mcp/query.py`：

```python
"""结构化语义查询构建。

MCP 不接受调用方传 SQL，只接受 视图 + 列 + 过滤条件，
由这里翻译成 SQL。列必须存在于 meta 目录，敏感列一律拒绝，
因此模型/客户端不可能通过 MCP 读到不该读的列。
"""

from __future__ import annotations

from typing import Any

from sqlglot import exp

from app.semantic.catalog import TableMeta

OPERATORS = {"=", "!=", ">", ">=", "<", "<=", "like", "in"}
_COMPARISON = {
    "=": exp.EQ,
    "!=": exp.NEQ,
    ">": exp.GT,
    ">=": exp.GTE,
    "<": exp.LT,
    "<=": exp.LTE,
}


class QueryBuildError(Exception):
    pass


def _table(tables: list[TableMeta], view: str) -> TableMeta:
    for table in tables:
        if table.table_name == view:
            return table
    raise QueryBuildError(f"未知视图：{view}")


def _column(table: TableMeta, name: str):
    for column in table.columns:
        if column.column_name == name:
            if column.is_sensitive:
                raise QueryBuildError(f"敏感列不允许访问：{name}")
            return column
    raise QueryBuildError(f"视图 {table.table_name} 不存在列 {name}")


def _condition(item: dict, table: TableMeta) -> exp.Expression:
    if not isinstance(item, dict):
        raise QueryBuildError("过滤条件必须是对象")
    name = str(item.get("column") or "")
    op = str(item.get("op") or "=").lower()
    if op not in OPERATORS:
        raise QueryBuildError(f"不支持的操作符：{op}")
    _column(table, name)

    value: Any = item.get("value")
    if op == "in":
        values = value if isinstance(value, list) else [value]
        if not values:
            raise QueryBuildError("in 条件不能为空")
        return exp.In(
            this=exp.column(name),
            expressions=[exp.convert(v) for v in values],
        )
    if op == "like":
        return exp.Like(
            this=exp.column(name),
            expression=exp.Literal.string(str(value)),
        )
    return _COMPARISON[op](this=exp.column(name), expression=exp.convert(value))


def build_semantic_query(
    view: str,
    filters: list[dict] | None,
    columns: list[str] | None,
    order_by: str | None,
    limit: int,
    tables: list[TableMeta],
    max_rows: int = 1000,
) -> str:
    table = _table(tables, view)

    selected = list(columns) if columns else [
        column.column_name for column in table.columns if not column.is_sensitive
    ]
    if not selected:
        raise QueryBuildError(f"视图 {view} 没有可查询的列")
    for name in selected:
        _column(table, name)

    statement = exp.select(*[exp.column(name) for name in selected]).from_(f"sem.{view}")
    for item in filters or []:
        statement = statement.where(_condition(item, table))

    if order_by:
        _column(table, order_by)
        statement = statement.order_by(exp.column(order_by))

    return statement.limit(min(int(limit), max_rows)).sql(dialect="postgres")
```

- [ ] **Step 4: 跑测试**

```powershell
cd agent-svc
python -m pytest tests/test_mcp_query.py -q
```

期望：9 passed。

---

## Task 6: 四个工具与审计包装

**Files:**
- Create: `agent-svc/app/mcp/tools.py`
- Test: `agent-svc/tests/test_mcp_tools.py`

- [ ] **Step 1: 写失败测试**

`tests/test_mcp_tools.py`：

```python
import pytest

from app.mcp import tools
from app.mcp.principal import Principal
from app.semantic.catalog import ColumnMeta, TableMeta
from app.semantic.executor import QueryResult


def _tables() -> list[TableMeta]:
    return [TableMeta("v_inventory_batch", "批次库存", None, None, "dept_id", [
        ColumnMeta("material_code", "物料编码", (), "varchar", None, False),
        ColumnMeta("qty_on_hand", "在库数量", (), "numeric", None, False),
    ])]


class _FakeAudit:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def start_run(self, run_id, user_id, mode="interactive") -> None:
        self.calls.append(("run", user_id, mode))

    def tool_call(self, run_id, user_id, seq, tool_name, args, duration_ms, ok,
                  mode="interactive") -> None:
        self.calls.append(("tool", tool_name, mode, ok))


@pytest.fixture
def buyer(monkeypatch):
    principal = Principal(user_id=2, user_name="buyer", dept_ids=[1, 2], data_scope="dept")
    monkeypatch.setattr(tools, "current_principal", lambda: principal)
    monkeypatch.setattr(tools, "cached_catalog", lambda dsn: (_tables(), []))
    return principal


def test_query_semantic_injects_scope_and_audits(monkeypatch, buyer) -> None:
    fake = _FakeAudit()
    monkeypatch.setattr(tools, "_audit_client", lambda: fake)
    captured = {}

    def fake_execute(dsn, sql, max_rows):
        captured["sql"] = sql
        return QueryResult(columns=["material_code"],
                           rows=[{"material_code": "M-01"}], truncated=False)

    monkeypatch.setattr(tools, "execute", fake_execute)

    result = tools.query_semantic("v_inventory_batch", columns=["material_code"], limit=5)

    assert "dept_id IN (1, 2)" in captured["sql"]
    assert result["rows"] == [{"material_code": "M-01"}]
    assert ("run", 2, "mcp") in fake.calls
    assert ("tool", "query_semantic", "mcp", True) in fake.calls


def test_full_scope_user_skips_predicate(monkeypatch) -> None:
    admin = Principal(user_id=1, user_name="admin", dept_ids=None, data_scope="all")
    monkeypatch.setattr(tools, "current_principal", lambda: admin)
    monkeypatch.setattr(tools, "cached_catalog", lambda dsn: (_tables(), []))
    monkeypatch.setattr(tools, "_audit_client", lambda: _FakeAudit())
    captured = {}

    def fake_execute(dsn, sql, max_rows):
        captured["sql"] = sql
        return QueryResult(columns=[], rows=[], truncated=False)

    monkeypatch.setattr(tools, "execute", fake_execute)

    tools.query_semantic("v_inventory_batch", columns=["material_code"])

    assert "dept_id IN" not in captured["sql"]


def test_create_receipt_draft_only_calls_actions(monkeypatch, buyer) -> None:
    fake = _FakeAudit()
    monkeypatch.setattr(tools, "_audit_client", lambda: fake)
    posted = {}

    class _Resp:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {"id": 42}

    def fake_post(url, headers=None, json=None, timeout=None):
        posted["url"] = url
        posted["body"] = json
        return _Resp()

    monkeypatch.setattr(tools.httpx, "post", fake_post)

    result = tools.create_receipt_draft(
        "PO-2026-0001", lines=[{"material_code": "M-01", "qty": 5}])

    assert posted["url"].endswith("/internal/agent/actions")
    assert posted["body"]["actionType"] == "create_receipt_draft"
    assert result["status"] == "pending"
    assert result["action_id"] == 42
    assert ("tool", "create_receipt_draft", "mcp", True) in fake.calls


def test_no_write_tools_registered() -> None:
    assert set(tools.TOOL_RISK) == {
        "query_semantic", "get_purchase_order", "get_inventory_batches",
        "create_receipt_draft",
    }
    assert "WRITE" not in tools.TOOL_RISK.values()
```

- [ ] **Step 2: 确认失败**

```powershell
cd agent-svc
python -m pytest tests/test_mcp_tools.py -q
```

期望：`ModuleNotFoundError: No module named 'app.mcp.tools'`。

- [ ] **Step 3: 实现工具**

`app/mcp/tools.py`：

```python
"""MCP 工具实现。

READ 走 sem 语义视图，复用 guard + scope + executor；
DRAFT 只写待确认动作，业务表由 Java 独占写入。
每次工具调用都会创建一条 mode='mcp' 的 run 并记录一次 tool_call，不存在旁路。
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx

from app.audit.client import AuditClient
from app.config import settings
from app.mcp.principal import Principal, current_principal
from app.mcp.query import build_semantic_query
from app.semantic.catalog import cached_catalog
from app.semantic.executor import execute
from app.semantic.guard import validate_sql
from app.semantic.scope import apply_scope

logger = logging.getLogger(__name__)

TOOL_RISK = {
    "query_semantic": "READ",
    "get_purchase_order": "READ",
    "get_inventory_batches": "READ",
    "create_receipt_draft": "DRAFT",
}

MAX_FILTERS = 8

ORDER_COLUMNS = ["po_no", "supplier_name", "order_date", "expected_date", "status",
                 "line_count", "total_qty", "received_qty"]

BATCH_COLUMNS = ["material_code", "material_name", "warehouse_code", "warehouse_name",
                 "batch_no", "qty_on_hand", "unit_cost", "in_date", "age_days"]


@dataclass
class Filter:
    column: str
    op: str = "="
    value: Any = field(default=None)


def _audit_client() -> AuditClient:
    return AuditClient(settings.erp_base_url, settings.erp_internal_token)


def _record(tool_name: str, args: dict, fn: Callable[[str], Any],
            principal: Principal, strict: bool) -> Any:
    run_id = str(uuid.uuid4())
    client = _audit_client()
    try:
        client.start_run(run_id, principal.user_id, mode="mcp")
    except Exception:
        if strict:
            raise
        logger.warning("MCP 审计 start_run 失败，只读工具继续执行", exc_info=True)

    started = time.monotonic()
    try:
        result = fn(run_id)
    except Exception:
        _safe_tool_call(client, run_id, principal, tool_name, args, started, False)
        raise
    _safe_tool_call(client, run_id, principal, tool_name, args, started, True)
    return result


def _safe_tool_call(client: AuditClient, run_id: str, principal: Principal,
                    tool_name: str, args: dict, started: float, ok: bool) -> None:
    try:
        client.tool_call(
            run_id, principal.user_id, 1, tool_name, args,
            int((time.monotonic() - started) * 1000), ok, mode="mcp")
    except Exception:
        logger.warning("MCP 审计 tool_call 失败", exc_info=True)


def _read(principal: Principal, view: str, filters: list[dict],
          columns: list[str] | None, order_by: str | None, limit: int) -> dict:
    tables, _ = cached_catalog(settings.meta_dsn)
    sql = build_semantic_query(view, filters, columns, order_by, limit, tables, settings.max_rows)
    guarded = validate_sql(sql)

    # 必须用完整目录构建，缺少登记项的视图才能被判为「需要全量权限」
    scope_columns = {f"sem.{table.table_name}": table.row_scope_column for table in tables}
    dept_ids = None if principal.data_scope == "all" else (principal.dept_ids or [])
    scoped = apply_scope(guarded.sql, scope_columns, dept_ids)

    result = execute(settings.ro_dsn, scoped, settings.max_rows)
    return {
        "view": view,
        "sql": scoped,
        "columns": result.columns,
        "rows": result.rows,
        "truncated": result.truncated,
    }


def _normalize(filters: list[Filter | dict] | None) -> list[dict]:
    items = filters or []
    if len(items) > MAX_FILTERS:
        raise ValueError(f"过滤条件最多 {MAX_FILTERS} 个")
    normalized = []
    for item in items:
        if isinstance(item, Filter):
            normalized.append({"column": item.column, "op": item.op, "value": item.value})
        elif isinstance(item, dict):
            normalized.append(item)
        else:
            raise ValueError("过滤条件格式不正确")
    return normalized


def query_semantic(
    view: str,
    filters: list[Filter] | None = None,
    columns: list[str] | None = None,
    order_by: str | None = None,
    limit: int = 100,
) -> dict:
    """按语义视图做结构化查询，只读，自动注入当前用户的数据范围。"""
    principal = current_principal()
    normalized = _normalize(filters)
    args = {"view": view, "filters": normalized, "columns": columns,
            "order_by": order_by, "limit": limit}
    return _record(
        "query_semantic", args,
        lambda _run_id: _read(principal, view, normalized, columns, order_by, limit),
        principal, strict=False)


def get_purchase_order(po_no: str) -> dict:
    """按采购单号查采购单头。金额列属敏感列，不返回。"""
    principal = current_principal()
    if not po_no:
        raise ValueError("po_no 不能为空")
    result = _record(
        "get_purchase_order", {"po_no": po_no},
        lambda _run_id: _read(
            principal, "v_purchase_order",
            [{"column": "po_no", "op": "=", "value": po_no}],
            ORDER_COLUMNS, None, 10),
        principal, strict=False)
    result["found"] = bool(result["rows"])
    return result


def get_inventory_batches(material_code: str) -> dict:
    """按物料编码查当前在库批次。金额列属敏感列，不返回。"""
    principal = current_principal()
    if not material_code:
        raise ValueError("material_code 不能为空")
    result = _record(
        "get_inventory_batches", {"material_code": material_code},
        lambda _run_id: _read(
            principal, "v_inventory_batch",
            [{"column": "material_code", "op": "=", "value": material_code}],
            BATCH_COLUMNS, "in_date", 200),
        principal, strict=False)
    result["found"] = bool(result["rows"])
    return result


def create_receipt_draft(
    po_no: str,
    receipt_date: str | None = None,
    lines: list[dict] | None = None,
    note: str | None = None,
) -> dict:
    """生成待确认收货草稿。不写业务表，必须人工审批后才会落库。"""
    principal = current_principal()
    if not po_no or len(po_no) > 32:
        raise ValueError("po_no 非法")
    args = {"po_no": po_no, "line_count": len(lines or [])}

    def run(run_id: str) -> dict:
        payload = {
            "runId": run_id,
            "actionType": "create_receipt_draft",
            "payload": {
                "po_no": po_no,
                "receipt_date": receipt_date,
                "lines": lines or [],
                "note": note,
            },
        }
        resp = httpx.post(
            f"{settings.erp_base_url}/internal/agent/actions",
            headers={"X-ERP-Internal-Token": settings.erp_internal_token},
            json=payload, timeout=5)
        if resp.status_code != 200:
            raise RuntimeError(f"创建草稿失败：{resp.status_code} {resp.text}")
        body = resp.json()
        return {
            "action_id": body["id"],
            "status": "pending",
            "message": "已生成待确认收货草稿，需人工审批后才会写入业务数据",
        }

    return _record("create_receipt_draft", args, run, principal, strict=True)
```

- [ ] **Step 4: 跑测试**

```powershell
cd agent-svc
python -m pytest tests/test_mcp_tools.py -q
```

期望：4 passed。

---

## Task 7: 五个资源

**Files:**
- Create: `agent-svc/app/mcp/resources.py`
- Test: `agent-svc/tests/test_mcp_resources.py`

- [ ] **Step 1: 写失败测试**

`tests/test_mcp_resources.py`：

```python
import json

from app.mcp import resources, tools
from app.semantic.catalog import ColumnMeta, MetricMeta, TableMeta


def _catalog():
    tables = [TableMeta("v_inventory_batch", "批次库存", "在库批次", "一行一个批次", "dept_id", [
        ColumnMeta("material_code", "物料编码", ("料号",), "varchar", None, False),
        ColumnMeta("amount", "库存金额", (), "numeric", "元", True),
    ])]
    metrics = [MetricMeta("turnover_ratio", "库存周转率", "出库成本/平均库存")]
    return tables, metrics


def test_catalog_resource_hides_sensitive_columns(monkeypatch) -> None:
    monkeypatch.setattr(resources, "cached_catalog", lambda dsn: _catalog())

    payload = json.loads(resources.catalog_tables())
    names = [column["name"] for table in payload for column in table["columns"]]

    assert "material_code" in names
    assert "amount" not in names


def test_metrics_resource_keeps_definition(monkeypatch) -> None:
    monkeypatch.setattr(resources, "cached_catalog", lambda dsn: _catalog())

    payload = json.loads(resources.catalog_metrics())

    assert payload[0]["code"] == "turnover_ratio"
    assert payload[0]["definition_note"] == "出库成本/平均库存"


def test_attribution_resource_is_honest_placeholder() -> None:
    payload = json.loads(resources.attribution_report("R-1"))

    assert payload["available"] is False
    assert payload["report_id"] == "R-1"


def test_contract_lists_every_tool_with_risk() -> None:
    payload = json.loads(resources.contract_tools())

    assert {item["name"] for item in payload["tools"]} == set(tools.TOOL_RISK)
    assert {item["risk"] for item in payload["tools"]} == {"READ", "DRAFT"}
```

- [ ] **Step 2: 确认失败**

```powershell
cd agent-svc
python -m pytest tests/test_mcp_resources.py -q
```

期望：`ModuleNotFoundError: No module named 'app.mcp.resources'`。

- [ ] **Step 3: 实现资源**

`app/mcp/resources.py`：

```python
"""MCP 资源。

资源回答的是「Agent 是怎么知道的」：字典、口径、审计流水都可查。
所有资源都只读，且只暴露当前 Key 对应用户自己的审计。
"""

from __future__ import annotations

import json

import httpx

from app.config import settings
from app.mcp.principal import current_principal
from app.mcp.tools import TOOL_RISK
from app.semantic.catalog import cached_catalog

RESOURCE_URIS = [
    "erp://catalog/tables",
    "erp://catalog/metrics",
    "erp://report/attribution/{report_id}",
    "erp://audit/runs",
    "erp://contract/tools",
]


def _dump(payload) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


def catalog_tables() -> str:
    tables, _ = cached_catalog(settings.meta_dsn)
    payload = [
        {
            "table": table.table_name,
            "name": table.name_cn,
            "description": table.description,
            "grain": table.grain,
            "columns": [
                {
                    "name": column.column_name,
                    "name_cn": column.name_cn,
                    "type": column.data_type,
                    "unit": column.unit,
                    "synonyms": list(column.synonyms),
                }
                for column in table.columns
                if not column.is_sensitive
            ],
        }
        for table in tables
    ]
    return _dump(payload)


def catalog_metrics() -> str:
    _, metrics = cached_catalog(settings.meta_dsn)
    return _dump([
        {"code": metric.code, "name_cn": metric.name_cn,
         "definition_note": metric.definition_note}
        for metric in metrics
    ])


def attribution_report(report_id: str) -> str:
    return _dump({
        "report_id": report_id,
        "available": False,
        "reason": "归因报告由 M3 场景提供，M2 只固定资源契约",
    })


def audit_runs() -> str:
    principal = current_principal()
    resp = httpx.get(
        f"{settings.erp_base_url}/internal/agent/runs",
        params={"userId": principal.user_id, "limit": 20},
        headers={"X-ERP-Internal-Token": settings.erp_internal_token},
        timeout=5)
    if resp.status_code != 200:
        raise RuntimeError(f"读取审计流水失败：{resp.status_code}")
    return _dump(resp.json())


def contract_tools() -> str:
    return _dump({
        "protocol": "mcp",
        "server": "erp-mcp",
        "tools": [
            {"name": name, "risk": risk,
             "note": "READ 只读；DRAFT 仅生成待确认动作，不写业务表"}
            for name, risk in TOOL_RISK.items()
        ],
        "resources": RESOURCE_URIS,
        "auth": "Authorization: Bearer <MCP API Key>",
        "audit": "每次调用落 erp.agent_run(mode='mcp') + erp.agent_tool_call",
    })
```

- [ ] **Step 4: 跑测试**

```powershell
cd agent-svc
python -m pytest tests/test_mcp_resources.py -q
```

期望：4 passed。

---

## Task 8: 装配 MCP Server 并挂载

**Files:**
- Create: `agent-svc/app/mcp/server.py`
- Modify: `agent-svc/app/main.py`

- [ ] **Step 1: 装配 server**

`app/mcp/server.py`：

```python
"""MCP Server 装配。

FastMCP 只负责协议；业务全部在 tools / resources 里，
这里不写业务逻辑，避免协议层与安全层纠缠。
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.mcp import resources, tools
from app.mcp.auth import PrincipalAuthMiddleware

INSTRUCTIONS = (
    "ERP 语义查询服务。所有查询都经过语义层与行级权限注入，"
    "调用者身份来自 MCP API Key。写操作只能生成待确认草稿，不会直接改业务数据。"
)

mcp = FastMCP(
    "erp-mcp",
    instructions=INSTRUCTIONS,
    stateless_http=True,
    streamable_http_path="/",
)

mcp.add_tool(tools.query_semantic)
mcp.add_tool(tools.get_purchase_order)
mcp.add_tool(tools.get_inventory_batches)
mcp.add_tool(tools.create_receipt_draft)

mcp.resource("erp://catalog/tables")(resources.catalog_tables)
mcp.resource("erp://catalog/metrics")(resources.catalog_metrics)
mcp.resource("erp://report/attribution/{report_id}")(resources.attribution_report)
mcp.resource("erp://audit/runs")(resources.audit_runs)
mcp.resource("erp://contract/tools")(resources.contract_tools)


def build_asgi() -> Any:
    """MCP 子应用。认证必须包在最外层，401 不进入协议层。"""
    return PrincipalAuthMiddleware(mcp.streamable_http_app())


@asynccontextmanager
async def mcp_lifespan():
    async with mcp.session_manager.run():
        yield
```

- [ ] **Step 2: 挂载到 FastAPI**

`app/main.py` 改为：

```python
from fastapi import FastAPI

from app.api import chat, health
from app.mcp.server import build_asgi, mcp_lifespan

app = FastAPI(title="erp-agent-svc", version="0.2.0", lifespan=mcp_lifespan)
app.include_router(health.router)
app.include_router(chat.router)
app.mount("/mcp", build_asgi())
```

- [ ] **Step 3: 跑全量测试**

```powershell
cd agent-svc
python -m pytest -q
```

期望：47 + 5 + 9 + 4 + 4 = 69 passed。

- [ ] **Step 4: 启动冒烟**

```powershell
cd agent-svc
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

另开终端：

```powershell
curl.exe -s http://127.0.0.1:8000/health
```

期望：`{"status":"ok","llm_configured":false}`。

无 Key 调 `/mcp`：

```powershell
curl.exe -s -o NUL -w "%{http_code}" -X POST http://127.0.0.1:8000/mcp `
  -H "Content-Type: application/json" `
  -H "Accept: application/json, text/event-stream" `
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{\"protocolVersion\":\"2024-11-05\",\"capabilities\":{},\"clientInfo\":{\"name\":\"smoke\",\"version\":\"0\"}}}"
```

期望：`401`。

> 若 `mcp.session_manager` 在当前 SDK 版本不存在，改为不传 `lifespan`，并在 `main.py` 中直接用 `app.mount("/mcp", build_asgi())`，同时把 MCP 子应用改用 `mcp.streamable_http_app()` 自带的 lifespan。改完必须重跑 Step 3 与 Step 4。

---

## Task 9: 端到端验收

- [ ] **Step 1: 起全栈并应用新 SQL**

```powershell
cd deploy
docker compose up -d --build
docker compose ps
```

如果 `pgdata` 是已有卷（initdb 不会重跑），手动应用：

```powershell
docker compose exec -T postgres psql -U erp_admin -d erp -f /docker-entrypoint-initdb.d/16_api_key.sql
```

- [ ] **Step 2: 验证 Key 已入库**

```powershell
docker compose exec postgres psql -U erp_admin -d erp -c "SELECT id, user_id, name, status FROM erp.sys_api_key;"
```

期望：两行，`demo-admin` 与 `demo-buyer`，`status='0'`。

- [ ] **Step 3: MCP initialize**

```powershell
curl.exe -s -X POST http://127.0.0.1:8000/mcp `
  -H "Authorization: Bearer erp_demo_buyer_key_0001" `
  -H "Content-Type: application/json" `
  -H "Accept: application/json, text/event-stream" `
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{\"protocolVersion\":\"2024-11-05\",\"capabilities\":{},\"clientInfo\":{\"name\":\"smoke\",\"version\":\"0\"}}}"
```

期望：`serverInfo.name` 为 `erp-mcp`。

- [ ] **Step 4: 验证权限注入**

```json
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"query_semantic","arguments":{"view":"v_inventory_batch","columns":["material_code","qty_on_hand"],"limit":3}}}
```

期望：返回 `sql` 含 `dept_id IN (1, 2)`。

- [ ] **Step 5: 验证敏感列被拒**

```json
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"query_semantic","arguments":{"view":"v_inventory_batch","columns":["amount"]}}}
```

期望：错误信息含「敏感列不允许访问」。

- [ ] **Step 6: 验证 DRAFT 不写业务表**

```powershell
docker compose exec postgres psql -U erp_admin -d erp -c "SELECT count(*) FROM erp.grn_receipt;"
```

记下数字，然后调 `create_receipt_draft`（`po_no` 用真实存在的单号），再查：

```sql
SELECT count(*) FROM erp.grn_receipt;
SELECT id, action_type, status FROM erp.agent_action ORDER BY id DESC LIMIT 3;
SELECT mode, count(*) FROM erp.agent_run GROUP BY mode;
SELECT tool_name, risk_level, ok FROM erp.agent_tool_call ORDER BY id DESC LIMIT 5;
```

期望：`grn_receipt` 数量不变；`agent_action` 新增 `pending`；`agent_run` 出现 `mcp`；`create_receipt_draft` 的 `risk_level` 为 `DRAFT`。

- [ ] **Step 7: 验证 Key 吊销生效**

```powershell
docker compose exec postgres psql -U erp_admin -d erp -c "UPDATE erp.sys_api_key SET status='1' WHERE name='demo-buyer';"
```

等 60 秒缓存过期后再调 Step 3，期望 `401`。验证完改回 `status='0'`。

- [ ] **Step 8: 回写 spec 与汇报**

把验收实测结果（与预期不符处、SDK 版本实际值）追加到 spec 第 7 节，不改历史结论。
