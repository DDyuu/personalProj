# M1-B 登录、C/S 客户端与全链路贯通实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 M1-A 的取数能力接到真实登录用户上，并用 Electron 客户端承载界面，使「登录 → 提问 → 受控 SQL → 结果与口径」成为一条可演示的完整链路。

**Architecture:** 客户端只认识 Java。Java 作为 BFF 校验 JWT、解析数据权限、注入 principal 后转发给 `agent-svc`，同时写审计。Python 服务不再对公网开放，只接受带内部令牌的请求。

**Tech Stack:** Spring Boot 3 + Spring Security + jjwt + PostgreSQL(pgcrypto)、Vue3 + Vite + Element Plus、Electron + electron-builder

**Spec:** `docs/superpowers/specs/2026-11-10-erp-agent-platform-design.md`（第 6、7.1、9、16 节）
**前置:** M0 与 M1-A 已完成（数据库全层、语义视图、NL2SQL 链路、44 个 Python 测试、16 个 Java 测试）

---

## 前置说明

### 一个必须先确认的架构决策（ADR-004）

spec 写的是「复用 RuoYi-Vue3 的用户/角色/菜单/部门/字典/日志」。但把完整的 RuoYi-Vue-Plus 工程并入现有 6 模块项目，会带来数千个文件、OSS/短信/工作流等无关功能，以及目录结构与构建方式的重构，**风险远大于收益，且对 M1-B 的目标（真实 principal + 客户端）没有帮助**。

本计划采用**能力移植**而非工程引入：

- **复用 RuoYi 的 RBAC 数据模型**（`sys_user` / `sys_role` / `sys_dept` / `sys_user_role` / `sys_role_dept`，表名与关键字段保持一致，`data_scope` 沿用 RuoYi 的取值语义）。
- **认证与鉴权用 Spring Security + JWT 自行实现**，代码量可控，与现有模块零冲突。
- 将来若需要 RuoYi 的管理后台（菜单、字典、代码生成），其前端可直接对接这套数据模型，后端不需要改表。

代价：M1-B 阶段没有菜单管理与代码生成器。这两项对作品集的价值低于「真实登录 + 数据权限贯通」，因此接受。

若你要求必须原样引入 RuoYi 工程，请先告知，本计划需要重写 Task 2–3。

### 当前链路的缺口

M1-A 的 `/chat` 用请求头传 principal，任何能访问 8000 端口的人都能伪造 `X-Data-Scope: all` 拿到全量数据。这是 M1-B 必须堵上的洞，做法是**把 `agent-svc` 收到内网，只允许 Java 带内部令牌转发**。

### 数据权限取值

沿用 RuoYi 的 `sys_role.data_scope`：

| 值 | 含义 | 本项目映射 |
|---|---|---|
| 1 | 全部数据权限 | `dataScope=all`，`deptIds=null` |
| 2 | 自定义数据权限 | `dataScope=dept`，`deptIds` 取自 `sys_role_dept` |
| 3 | 本部门数据权限 | `dataScope=dept`，`deptIds=[用户所在部门]` |
| 5 | 仅本人 | 本阶段不支持，按 3 处理并在响应里注明 |

一个用户多角色时取并集；只要有一个角色是 `1`，就视为全量。

---

## 文件结构

```
personalProj/
  deploy/initdb/
    15_rbac.sql                       新增：RBAC 表与种子账号
  erp/erp-admin/
    pom.xml                           修改：Security + jjwt 依赖
    src/main/java/com/erp/admin/
      security/
        SecurityConfig.java           新增：无状态过滤链
        JwtService.java               新增：签发与校验
        JwtAuthFilter.java            新增：从 Bearer 解析用户
        LoginUser.java                新增：认证主体
        AuthController.java           新增：/api/auth/login、/api/auth/me
        DataScopeResolver.java        新增：按角色算 deptIds 与 dataScope
        UserMapper.java               新增：查用户、角色、部门
      agent/
        AgentChatController.java      新增：BFF 转发 + 审计
        AgentChatClient.java          新增：调 agent-svc
    src/main/resources/
      application.yml                 修改：jwt 与 agent-svc 配置
  agent-svc/app/api/chat.py           修改：要求内部令牌
  agent-svc/tests/test_chat_auth.py   新增：无令牌被拒
  desktop/                            Electron 客户端
    package.json
    electron/main.js
    electron/preload.js
    index.html
    vite.config.js
    src/main.js
    src/App.vue
    src/api.js
    src/views/LoginView.vue
    src/views/ChatView.vue
  deploy/
    docker-compose.yml                修改：加入 erp-admin
    erp-admin.Dockerfile              新增
```

---

## Task 1: RBAC 表与种子账号

**Files:**
- Create: `deploy/initdb/15_rbac.sql`

- [ ] **Step 1: 编写 RBAC 脚本**

`deploy/initdb/15_rbac.sql`：

```sql
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE erp.sys_dept (
  dept_id     bigserial PRIMARY KEY,
  parent_id   bigint       NOT NULL DEFAULT 0,
  ancestors   varchar(255) NOT NULL DEFAULT '',
  dept_name   varchar(64)  NOT NULL,
  order_num   int          NOT NULL DEFAULT 0,
  status      char(1)      NOT NULL DEFAULT '0',
  del_flag    char(1)      NOT NULL DEFAULT '0',
  create_time timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.sys_user (
  user_id     bigserial PRIMARY KEY,
  dept_id     bigint,
  user_name   varchar(30)  NOT NULL UNIQUE,
  nick_name   varchar(30)  NOT NULL,
  password    varchar(100) NOT NULL,
  status      char(1)      NOT NULL DEFAULT '0',
  del_flag    char(1)      NOT NULL DEFAULT '0',
  create_time timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.sys_role (
  role_id     bigserial PRIMARY KEY,
  role_name   varchar(30)  NOT NULL,
  role_key    varchar(100) NOT NULL UNIQUE,
  data_scope  char(1)      NOT NULL DEFAULT '3',
  status      char(1)      NOT NULL DEFAULT '0',
  del_flag    char(1)      NOT NULL DEFAULT '0',
  create_time timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE erp.sys_user_role (
  user_id bigint NOT NULL,
  role_id bigint NOT NULL,
  PRIMARY KEY (user_id, role_id)
);

CREATE TABLE erp.sys_role_dept (
  role_id bigint NOT NULL,
  dept_id bigint NOT NULL,
  PRIMARY KEY (role_id, dept_id)
);

INSERT INTO erp.sys_dept (dept_id, parent_id, ancestors, dept_name, order_num) VALUES
  (1, 0, '0',   '集团总部', 1),
  (2, 1, '0,1', '采购部',   2);

INSERT INTO erp.sys_user (dept_id, user_name, nick_name, password) VALUES
  (1, 'admin', '管理员', crypt('admin123', gen_salt('bf'))),
  (2, 'buyer', '采购员', crypt('buyer123', gen_salt('bf')));

INSERT INTO erp.sys_role (role_name, role_key, data_scope) VALUES
  ('超级管理员', 'admin', '1'),
  ('采购专员',   'buyer', '2');

INSERT INTO erp.sys_user_role (user_id, role_id)
SELECT u.user_id, r.role_id FROM erp.sys_user u, erp.sys_role r
WHERE (u.user_name = 'admin' AND r.role_key = 'admin')
   OR (u.user_name = 'buyer' AND r.role_key = 'buyer');

INSERT INTO erp.sys_role_dept (role_id, dept_id)
SELECT r.role_id, d.dept_id FROM erp.sys_role r, erp.sys_dept d
WHERE r.role_key = 'buyer' AND d.dept_id IN (1, 2);
```

`pgcrypto` 的 `crypt(..., gen_salt('bf'))` 产出 `$2a$` 前缀的 BCrypt 串，与 Spring Security 的 `BCryptPasswordEncoder` 兼容。

- [ ] **Step 2: 应用到运行中的库（不要 down -v）**

```bash
docker exec -i erp-postgres psql -U erp_admin -d erp -f - < deploy/initdb/15_rbac.sql
```

Windows PowerShell 不支持 `<` 重定向，改用：

```bash
Get-Content deploy/initdb/15_rbac.sql -Raw | docker exec -i erp-postgres psql -U erp_admin -d erp
```

- [ ] **Step 3: 验证种子**

```bash
docker exec erp-postgres psql -U erp_admin -d erp -c "SELECT user_name, dept_id, left(password,7) AS pwd_prefix FROM erp.sys_user;"
docker exec erp-postgres psql -U erp_admin -d erp -c "SELECT r.role_key, r.data_scope, count(rd.dept_id) AS dept_cnt FROM erp.sys_role r LEFT JOIN erp.sys_role_dept rd ON rd.role_id = r.role_id GROUP BY 1,2 ORDER BY 1;"
```

期望：两个用户，`pwd_prefix` 均为 `$2a$06$`；`admin` 的 `dept_cnt` 为 0（全量权限不需要 role_dept），`buyer` 为 2。

- [ ] **Step 4: 验证 BCrypt 可校验**

```bash
docker exec erp-postgres psql -U erp_admin -d erp -c "SELECT user_name, password = crypt('admin123', password) AS ok FROM erp.sys_user WHERE user_name='admin';"
```

期望：`ok = t`。

---

## Task 2: Spring Security 与登录接口

**Files:**
- Modify: `erp/erp-admin/pom.xml`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/security/JwtService.java`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/security/LoginUser.java`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/security/UserMapper.java`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/security/JwtAuthFilter.java`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/security/SecurityConfig.java`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/security/AuthController.java`
- Modify: `erp/erp-admin/src/main/resources/application.yml`
- Test: `erp/erp-admin/src/test/java/com/erp/admin/security/JwtServiceTest.java`

- [ ] **Step 1: 加依赖**

在 `erp/erp-admin/pom.xml` 的 `<dependencies>` 增加：

```xml
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-security</artifactId>
    </dependency>
    <dependency>
      <groupId>io.jsonwebtoken</groupId>
      <artifactId>jjwt-api</artifactId>
      <version>0.12.6</version>
    </dependency>
    <dependency>
      <groupId>io.jsonwebtoken</groupId>
      <artifactId>jjwt-impl</artifactId>
      <version>0.12.6</version>
      <scope>runtime</scope>
    </dependency>
    <dependency>
      <groupId>io.jsonwebtoken</groupId>
      <artifactId>jjwt-jackson</artifactId>
      <version>0.12.6</version>
      <scope>runtime</scope>
    </dependency>
    <dependency>
      <groupId>org.springframework.security</groupId>
      <artifactId>spring-security-test</artifactId>
      <scope>test</scope>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-test</artifactId>
      <scope>test</scope>
    </dependency>
```

`spring-boot-starter-test` 是必需的：`erp-admin` 原先没有任何测试依赖，缺少它测试无法编译。

- [ ] **Step 2: 写失败测试**

`erp/erp-admin/src/test/java/com/erp/admin/security/JwtServiceTest.java`：

```java
package com.erp.admin.security;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class JwtServiceTest {

    private final JwtService service =
            new JwtService("test-secret-key-must-be-at-least-32-bytes", 3600);

    @Test
    void shouldIssueAndParseToken() {
        String token = service.issue(7L, "buyer");

        assertThat(service.parseUserId(token)).isEqualTo(7L);
        assertThat(service.parseUserName(token)).isEqualTo("buyer");
    }

    @Test
    void shouldRejectTamperedToken() {
        String token = service.issue(7L, "buyer");
        String tampered = token.substring(0, token.length() - 2) + "xx";

        assertThat(service.parseUserId(tampered)).isNull();
    }

    @Test
    void shouldRejectGarbage() {
        assertThat(service.parseUserId("not-a-token")).isNull();
    }
}
```

- [ ] **Step 3: 实现 JwtService**

```java
package com.erp.admin.security;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import javax.crypto.SecretKey;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Date;

@Component
public class JwtService {

    private final SecretKey key;
    private final long ttlSeconds;

    public JwtService(@Value("${erp.jwt.secret}") String secret,
                      @Value("${erp.jwt.ttl-seconds}") long ttlSeconds) {
        this.key = Keys.hmacShaKeyFor(secret.getBytes(StandardCharsets.UTF_8));
        this.ttlSeconds = ttlSeconds;
    }

    public String issue(Long userId, String userName) {
        Instant now = Instant.now();
        return Jwts.builder()
                .subject(String.valueOf(userId))
                .claim("userName", userName)
                .issuedAt(Date.from(now))
                .expiration(Date.from(now.plusSeconds(ttlSeconds)))
                .signWith(key)
                .compact();
    }

    public Long parseUserId(String token) {
        Claims claims = parse(token);
        return claims == null ? null : Long.valueOf(claims.getSubject());
    }

    public String parseUserName(String token) {
        Claims claims = parse(token);
        return claims == null ? null : claims.get("userName", String.class);
    }

    private Claims parse(String token) {
        try {
            return Jwts.parser().verifyWith(key).build()
                    .parseSignedClaims(token).getPayload();
        } catch (RuntimeException e) {
            return null;
        }
    }
}
```

- [ ] **Step 4: 实现登录主体与数据权限解析**

`LoginUser.java`：

```java
package com.erp.admin.security;

import java.util.List;

public record LoginUser(Long userId,
                        String userName,
                        String nickName,
                        Long deptId,
                        List<Long> deptIds,
                        String dataScope) {
}
```

`UserMapper.java`：

```java
package com.erp.admin.security;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Map;

@Repository
public class UserMapper {

    private final JdbcTemplate jdbc;

    public UserMapper(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public Map<String, Object> findByUserName(String userName) {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT user_id, user_name, nick_name, password, dept_id "
                        + "FROM erp.sys_user WHERE user_name = ? AND status = '0' AND del_flag = '0'",
                userName);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public List<String> findRoleScopes(Long userId) {
        return jdbc.queryForList(
                "SELECT r.data_scope FROM erp.sys_role r "
                        + "JOIN erp.sys_user_role ur ON ur.role_id = r.role_id "
                        + "WHERE ur.user_id = ? AND r.status = '0' AND r.del_flag = '0'",
                String.class, userId);
    }

    public List<Long> findRoleDeptIds(Long userId) {
        return jdbc.queryForList(
                "SELECT DISTINCT rd.dept_id FROM erp.sys_role_dept rd "
                        + "JOIN erp.sys_user_role ur ON ur.role_id = rd.role_id "
                        + "WHERE ur.user_id = ? ORDER BY rd.dept_id",
                Long.class, userId);
    }
}
```

`findRoleDeptIds` 必须带 `ORDER BY rd.dept_id`：`SELECT DISTINCT` 在 PostgreSQL 下不保证返回顺序，实测曾返回 `[2,1]`，会让「部门范围」这种有序语义变得不稳定，也让断言与日志难以比对。

`DataScopeResolver.java`：

```java
package com.erp.admin.security;

import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;

/**
 * 把 RuoYi 的 data_scope 语义翻译成本项目使用的 (dataScope, deptIds)。
 * 多角色取并集；任一角色为 1（全部数据），则整体视为全量。
 */
@Component
public class DataScopeResolver {

    private final UserMapper userMapper;

    public DataScopeResolver(UserMapper userMapper) {
        this.userMapper = userMapper;
    }

    public LoginUser resolve(Long userId, String userName, String nickName, Long deptId) {
        List<String> scopes = userMapper.findRoleScopes(userId);

        if (scopes.contains("1")) {
            return new LoginUser(userId, userName, nickName, deptId, null, "all");
        }

        List<Long> deptIds = new ArrayList<>();
        for (String scope : scopes) {
            if ("2".equals(scope)) {
                deptIds.addAll(userMapper.findRoleDeptIds(userId));
            } else if ("3".equals(scope) || "5".equals(scope)) {
                if (deptId != null) {
                    deptIds.add(deptId);
                }
            }
        }

        List<Long> distinct = deptIds.stream().distinct().toList();
        return new LoginUser(userId, userName, nickName, deptId, distinct, "dept");
    }
}
```

- [ ] **Step 5: 实现过滤器与安全配置**

`JwtAuthFilter.java`：

```java
package com.erp.admin.security;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.List;

@Component
public class JwtAuthFilter extends OncePerRequestFilter {

    private final JwtService jwtService;

    public JwtAuthFilter(JwtService jwtService) {
        this.jwtService = jwtService;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request,
                                    HttpServletResponse response,
                                    FilterChain chain) throws ServletException, IOException {
        String header = request.getHeader("Authorization");
        if (header != null && header.startsWith("Bearer ")) {
            String token = header.substring(7);
            Long userId = jwtService.parseUserId(token);
            String userName = jwtService.parseUserName(token);
            if (userId != null) {
                var auth = new UsernamePasswordAuthenticationToken(userId, userName, List.of());
                SecurityContextHolder.getContext().setAuthentication(auth);
            }
        }
        chain.doFilter(request, response);
    }
}
```

`SecurityConfig.java`：

```java
package com.erp.admin.security;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpStatus;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.HttpStatusEntryPoint;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.CorsConfigurationSource;
import org.springframework.web.cors.UrlBasedCorsConfigurationSource;

import java.util.List;

@Configuration
public class SecurityConfig {

    private final JwtAuthFilter jwtAuthFilter;

    public SecurityConfig(JwtAuthFilter jwtAuthFilter) {
        this.jwtAuthFilter = jwtAuthFilter;
    }

    @Bean
    public PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder();
    }

    @Bean
    public SecurityFilterChain filterChain(HttpSecurity http) throws Exception {
        http
                .csrf(csrf -> csrf.disable())
                .cors(cors -> cors.configurationSource(corsSource()))
                .sessionManagement(sm -> sm.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .exceptionHandling(ex -> ex.authenticationEntryPoint(
                        new HttpStatusEntryPoint(HttpStatus.UNAUTHORIZED)))
                .authorizeHttpRequests(auth -> auth
                        .requestMatchers("/api/auth/login", "/actuator/health",
                                "/error", "/internal/agent/**").permitAll()
                        .anyRequest().authenticated())
                .addFilterBefore(jwtAuthFilter, UsernamePasswordAuthenticationFilter.class);
        return http.build();
    }

    @Bean
    public CorsConfigurationSource corsSource() {
        CorsConfiguration config = new CorsConfiguration();
        config.setAllowedOrigins(List.of("*"));
        config.setAllowedMethods(List.of("GET", "POST", "OPTIONS"));
        config.setAllowedHeaders(List.of("*"));
        UrlBasedCorsConfigurationSource source = new UrlBasedCorsConfigurationSource();
        source.registerCorsConfiguration("/**", config);
        return source;
    }
}
```

`/internal/agent/**` 放行是刻意的：它由内部令牌守护（M1-A 已实现），不依赖 JWT。CORS 放开 `*` 是为了 Electron 与本地 Vite 开发；生产环境应收窄。

- [ ] **Step 6: 实现登录与当前用户接口**

`AuthController.java`：

```java
package com.erp.admin.security;

import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.Map;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    private final UserMapper userMapper;
    private final DataScopeResolver dataScopeResolver;
    private final JwtService jwtService;
    private final PasswordEncoder passwordEncoder;

    public AuthController(UserMapper userMapper,
                          DataScopeResolver dataScopeResolver,
                          JwtService jwtService,
                          PasswordEncoder passwordEncoder) {
        this.userMapper = userMapper;
        this.dataScopeResolver = dataScopeResolver;
        this.jwtService = jwtService;
        this.passwordEncoder = passwordEncoder;
    }

    public record LoginRequest(String username, String password) {
    }

    public record LoginResponse(String token, Long userId, String userName,
                                String nickName, Long deptId,
                                java.util.List<Long> deptIds, String dataScope) {
    }

    @PostMapping("/login")
    public LoginResponse login(@RequestBody LoginRequest request) {
        Map<String, Object> row = userMapper.findByUserName(request.username());
        if (row == null || !passwordEncoder.matches(request.password(),
                String.valueOf(row.get("password")))) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户名或密码错误");
        }

        Long userId = ((Number) row.get("user_id")).longValue();
        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        String nickName = String.valueOf(row.get("nick_name"));

        LoginUser user = dataScopeResolver.resolve(userId, request.username(), nickName, deptId);
        String token = jwtService.issue(userId, request.username());

        return new LoginResponse(token, user.userId(), user.userName(), user.nickName(),
                user.deptId(), user.deptIds(), user.dataScope());
    }

    @GetMapping("/me")
    public LoginResponse me(Authentication authentication) {
        Long userId = (Long) authentication.getPrincipal();
        Map<String, Object> row = userMapper.findById(userId);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户不存在");
        }

        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        String userName = String.valueOf(row.get("user_name"));
        LoginUser user = dataScopeResolver.resolve(userId, userName,
                String.valueOf(row.get("nick_name")), deptId);

        return new LoginResponse(null, user.userId(), user.userName(), user.nickName(),
                user.deptId(), user.deptIds(), user.dataScope());
    }
}
```

在 `UserMapper` 中补 `findById`：

```java
    public Map<String, Object> findById(Long userId) {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT user_id, user_name, nick_name, dept_id "
                        + "FROM erp.sys_user WHERE user_id = ? AND status = '0' AND del_flag = '0'",
                userId);
        return rows.isEmpty() ? null : rows.get(0);
    }
```

- [ ] **Step 7: 配置**

在 `erp/erp-admin/src/main/resources/application.yml` 追加：

```yaml
erp:
  jwt:
    secret: ${ERP_JWT_SECRET:local-dev-secret-key-at-least-32-bytes-long}
    ttl-seconds: 28800
  agent-svc:
    base-url: ${AGENT_SVC_URL:http://127.0.0.1:8000}
```

- [ ] **Step 8: 运行测试**

```bash
mvn -f erp/pom.xml -pl erp-admin -am test "-Dtest=JwtServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false"
```

期望：`Tests run: 3, Failures: 0, Errors: 0`。

---

## Task 3: BFF 转发与审计

**Files:**
- Create: `erp/erp-admin/src/main/java/com/erp/admin/agent/AgentChatClient.java`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/agent/AgentChatController.java`
- Test: `erp/erp-admin/src/test/java/com/erp/admin/agent/AgentChatControllerTest.java`

客户端只认识 Java。Java 校验 JWT、解析数据权限、注入内部令牌与 principal 后转发。

- [ ] **Step 1: 写失败测试**

```java
package com.erp.admin.agent;

import com.erp.agent.audit.AgentAuditService;
import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = AgentChatController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class AgentChatControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private JwtService jwtService;

    @MockBean
    private AgentChatClient agentChatClient;

    @MockBean
    private DataScopeResolver dataScopeResolver;

    @MockBean
    private UserMapper userMapper;

    @MockBean
    private AgentAuditService agentAuditService;

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(post("/api/agent/chat")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"question\":\"库存有多少\"}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldForwardWithResolvedPrincipal() throws Exception {
        when(userMapper.findById(7L)).thenReturn(java.util.Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(any(), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, List.of(1L, 2L), "dept"));
        when(agentChatClient.chat(any())).thenReturn("{\"sql\":\"SELECT 1\"}");

        mockMvc.perform(post("/api/agent/chat")
                        .with(authentication(new UsernamePasswordAuthenticationToken(7L, "buyer", List.of())))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"question\":\"库存有多少\"}"))
                .andExpect(status().isOk());
    }
}
```

- [ ] **Step 2: 实现客户端**

`AgentChatClient.java`：

```java
package com.erp.admin.agent;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.util.Map;

/**
 * 必须显式指定 SimpleClientHttpRequestFactory。
 * JDK HttpClient 默认会发 Upgrade: h2c 与 chunked 请求体，uvicorn 会直接丢弃该请求
 * （日志报 Unsupported upgrade request），FastAPI 收到空 body 后返回 422。
 */
@Component
public class AgentChatClient {

    private final RestClient client;
    private final String internalToken;

    public AgentChatClient(@Value("${erp.agent-svc.base-url}") String baseUrl,
                           @Value("${erp.internal-token}") String internalToken) {
        this.client = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(new SimpleClientHttpRequestFactory())
                .build();
        this.internalToken = internalToken;
    }

    public String chat(Map<String, Object> payload) {
        return client.post()
                .uri("/chat")
                .header("X-ERP-Internal-Token", internalToken)
                .body(payload)
                .retrieve()
                .body(String.class);
    }
}
```

- [ ] **Step 3: 实现 BFF 控制器**

```java
package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import com.erp.agent.audit.AgentAuditService;
import com.erp.agent.audit.RunContext;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/api/agent")
public class AgentChatController {

    private final AgentChatClient agentChatClient;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;
    private final AgentAuditService auditService;

    public AgentChatController(AgentChatClient agentChatClient,
                               DataScopeResolver dataScopeResolver,
                               UserMapper userMapper,
                               AgentAuditService auditService) {
        this.agentChatClient = agentChatClient;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
        this.auditService = auditService;
    }

    public record ChatRequest(String question) {
    }

    @PostMapping(value = "/chat", produces = MediaType.APPLICATION_JSON_VALUE)
    public String chat(@RequestBody ChatRequest request, Authentication authentication) {
        Long userId = (Long) authentication.getPrincipal();
        Map<String, Object> row = userMapper.findById(userId);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户不存在");
        }

        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        LoginUser user = dataScopeResolver.resolve(userId,
                String.valueOf(row.get("user_name")),
                String.valueOf(row.get("nick_name")), deptId);

        UUID runId = UUID.randomUUID();
        auditService.startRun(runId, userId, "interactive");

        Map<String, Object> payload = new HashMap<>();
        payload.put("question", request.question());
        payload.put("user_id", userId);
        payload.put("dept_ids", user.deptIds());
        payload.put("data_scope", user.dataScope());

        long started = System.currentTimeMillis();
        try {
            String response = agentChatClient.chat(payload);
            auditService.recordToolCall(
                    new RunContext(runId, userId, "interactive"),
                    1, "query_semantic", Map.of("question", request.question()),
                    (int) (System.currentTimeMillis() - started), true);
            return response;
        } catch (RuntimeException e) {
            auditService.recordToolCall(
                    new RunContext(runId, userId, "interactive"),
                    1, "query_semantic", Map.of("question", request.question()),
                    (int) (System.currentTimeMillis() - started), false);
            throw e;
        }
    }
}
```

**注意**：`query_semantic` 在 `ToolRiskRegistry` 里默认解析为 `READ`，所以能通过 `recordToolCall` 的 WRITE 拦截。

- [ ] **Step 4: 运行测试**

```bash
mvn -f erp/pom.xml -pl erp-admin -am test "-Dtest=AgentChatControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false"
```

期望：`Tests run: 2, Failures: 0, Errors: 0`。

若 `shouldRequireAuthentication` 返回 403 而非 401，说明 `@WebMvcTest` 没加载安全过滤链。需要给测试类加 `@Import(SecurityConfig.class)` 与 `@MockBean JwtAuthFilter`，或改为断言 `is4xxClientError()`。**优先修到能区分 401，因为 401 与 403 的语义差异会影响客户端行为。**

---

## Task 4: Python 侧只接受内部令牌

**Files:**
- Modify: `agent-svc/app/api/chat.py`
- Test: `agent-svc/tests/test_chat_auth.py`

M1-A 的 `/chat` 用请求头传 principal，任何能访问 8000 端口的人都能伪造全量权限。这一步把它收口。

- [ ] **Step 1: 写失败测试**

```python
from fastapi.testclient import TestClient

from app.main import app


def test_chat_rejects_without_internal_token() -> None:
    client = TestClient(app)

    response = client.post("/chat", json={"question": "库存有多少"},
                           headers={"X-User-Id": "1", "X-Data-Scope": "all"})

    assert response.status_code == 403


def test_chat_rejects_wrong_internal_token() -> None:
    client = TestClient(app)

    response = client.post("/chat", json={"question": "库存有多少"},
                           headers={"X-ERP-Internal-Token": "wrong"})

    assert response.status_code == 403
```

- [ ] **Step 2: 修改 `chat.py`**

`agent-svc/app/api/chat.py` 的完整内容（替换原文件）：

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
    user_id: int = 0
    dept_ids: list[int] | None = None
    data_scope: str = "dept"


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
    return [m.definition_note for m in metrics
            if m.name_cn in question and m.definition_note]


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    x_erp_internal_token: str = Header(default=""),
) -> ChatResponse:
    if x_erp_internal_token != settings.erp_internal_token:
        raise HTTPException(status_code=403, detail="forbidden")

    if request.user_id <= 0:
        raise HTTPException(status_code=400, detail="缺少 user_id")

    dept_ids = None if request.data_scope == "all" else (request.dept_ids or [])

    tables, metrics = _catalog()
    llm = build_llm(
        settings.llm_base_url, settings.llm_api_key,
        settings.llm_model, settings.llm_timeout_seconds,
    )

    outcome = run_nl2sql(
        question=request.question,
        principal=Principal(user_id=request.user_id,
                            data_scope=request.data_scope,
                            dept_ids=dept_ids),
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

三处关键变化：新增 `X-ERP-Internal-Token` 校验；principal 从请求头搬到请求体（由 Java 填入）；`user_id <= 0` 直接拒绝。

- [ ] **Step 3: 运行全部测试**

```bash
python -m pytest agent-svc/tests -q
```

期望：`46 passed`（44 + 2）。

**注意**：M1-A 的 `test_health.py` 不涉及 `/chat`，不受影响。若有既有测试直接调 `/chat` 且未带令牌，需要一并补上 `X-ERP-Internal-Token` 头——这属于修改测试以适配新的安全契约，是允许的；但**不允许**为此放宽令牌校验。

---

## Task 5: Electron 工程骨架

**Files:**
- Create: `desktop/package.json`
- Create: `desktop/electron/main.js`
- Create: `desktop/electron/preload.js`
- Create: `desktop/vite.config.js`
- Create: `desktop/index.html`
- Create: `desktop/src/main.js`
- Create: `desktop/src/App.vue`
- Create: `desktop/src/api.js`

- [ ] **Step 1: `package.json`**

```json
{
  "name": "erp-desktop",
  "version": "0.1.0",
  "private": true,
  "main": "electron/main.js",
  "scripts": {
    "dev:renderer": "vite",
    "build:renderer": "vite build",
    "dev": "concurrently \"npm:dev:renderer\" \"wait-on http://127.0.0.1:5173 && cross-env ELECTRON_RENDERER_URL=http://127.0.0.1:5173 electron .\"",
    "start": "npm run build:renderer && electron .",
    "pack": "npm run build:renderer && electron-builder --win portable"
  },
  "dependencies": {
    "vue": "^3.5.0",
    "element-plus": "^2.8.0"
  },
  "devDependencies": {
    "@vitejs/plugin-vue": "^5.1.0",
    "vite": "^5.4.0",
    "electron": "^32.0.0",
    "electron-builder": "^25.0.0",
    "concurrently": "^9.0.0",
    "wait-on": "^8.0.0",
    "cross-env": "^7.0.3"
  },
  "build": {
    "appId": "com.erp.desktop",
    "productName": "ERP Agent",
    "files": ["electron/**", "dist/**"],
    "win": { "target": "portable" }
  }
}
```

- [ ] **Step 2: 主进程**

`desktop/electron/main.js`：

```javascript
const { app, BrowserWindow, ipcMain } = require('electron');
const path = require('node:path');

const BACKEND_URL = process.env.ERP_BACKEND_URL || 'http://127.0.0.1:8080';

function createWindow() {
  const win = new BrowserWindow({
    width: 1280,
    height: 820,
    title: 'ERP Agent',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  const devUrl = process.env.ELECTRON_RENDERER_URL;
  if (devUrl) {
    win.loadURL(devUrl);
  } else {
    win.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  }
}

app.whenReady().then(() => {
  ipcMain.handle('erp:backend-url', () => BACKEND_URL);
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
```

- [ ] **Step 3: 预加载（白名单桥）**

`desktop/electron/preload.js`：

```javascript
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('erpBridge', {
  getBackendUrl: () => ipcRenderer.invoke('erp:backend-url')
});
```

只暴露一个只读方法。**不暴露任何可直连数据库或绕过服务端权限的能力**，这是 spec 16.4 的硬约束。

- [ ] **Step 4: Vite 与入口**

`desktop/vite.config.js`：

```javascript
import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

export default defineConfig({
  plugins: [vue()],
  base: './',
  build: { outDir: 'dist', emptyOutDir: true },
  server: { port: 5173, host: '127.0.0.1' }
});
```

`desktop/index.html`：

```html
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta http-equiv="Content-Security-Policy"
          content="default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' http://127.0.0.1:*" />
    <title>ERP Agent</title>
  </head>
  <body>
    <div id="app"></div>
    <script type="module" src="/src/main.js"></script>
  </body>
</html>
```

`desktop/src/main.js`：

```javascript
import { createApp } from 'vue';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import App from './App.vue';

createApp(App).use(ElementPlus).mount('#app');
```

`desktop/src/App.vue`（最小路由，用状态切换，不引入 vue-router）：

```vue
<template>
  <LoginView v-if="!session" @logged-in="onLoggedIn" />
  <ChatView v-else :session="session" @logout="onLogout" />
</template>

<script setup>
import { ref } from 'vue';
import LoginView from './views/LoginView.vue';
import ChatView from './views/ChatView.vue';

const session = ref(null);

function onLoggedIn(value) {
  session.value = value;
}

function onLogout() {
  session.value = null;
}
</script>
```

- [ ] **Step 5: API 封装**

`desktop/src/api.js`：

```javascript
let backendUrl = 'http://127.0.0.1:8080';

export async function initBackend() {
  if (window.erpBridge?.getBackendUrl) {
    backendUrl = await window.erpBridge.getBackendUrl();
  }
}

export function getBackendUrl() {
  return backendUrl;
}

export async function login(username, password) {
  const response = await fetch(`${backendUrl}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password })
  });
  if (!response.ok) {
    throw new Error(response.status === 401 ? '用户名或密码错误' : `登录失败(${response.status})`);
  }
  return response.json();
}

export async function ask(token, question) {
  const response = await fetch(`${backendUrl}/api/agent/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({ question })
  });
  if (!response.ok) {
    throw new Error(`请求失败(${response.status})`);
  }
  return response.json();
}
```

- [ ] **Step 6: 安装依赖并验证构建**

```bash
cd desktop && npm install && npm run build:renderer
```

期望：`dist/index.html` 生成。

若 `npm install` 因 Electron 二进制下载失败（网络受限），如实报告；`build:renderer` 不依赖 Electron 二进制，应当能通过。

---

## Task 6: 登录页与对话页

**Files:**
- Create: `desktop/src/views/LoginView.vue`
- Create: `desktop/src/views/ChatView.vue`

- [ ] **Step 1: 登录页**

```vue
<template>
  <div class="login-wrap">
    <div class="login-card">
      <h2>ERP Agent</h2>
      <p class="hint">用一个账号登录，数据权限由角色决定</p>
      <el-input v-model="username" placeholder="用户名" />
      <el-input v-model="password" type="password" placeholder="密码" show-password
                @keyup.enter="submit" />
      <el-button type="primary" :loading="loading" @click="submit">登录</el-button>
      <p v-if="error" class="error">{{ error }}</p>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue';
import { login } from '../api';

const emit = defineEmits(['logged-in']);
const username = ref('buyer');
const password = ref('buyer123');
const loading = ref(false);
const error = ref('');

async function submit() {
  loading.value = true;
  error.value = '';
  try {
    emit('logged-in', await login(username.value, password.value));
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
</script>

<style scoped>
.login-wrap { display: flex; align-items: center; justify-content: center; height: 100vh; }
.login-card { width: 320px; display: flex; flex-direction: column; gap: 12px; }
.hint { color: #888; font-size: 12px; margin: 0 0 8px; }
.error { color: #e8463a; font-size: 12px; margin: 0; }
</style>
```

- [ ] **Step 2: 对话页**

```vue
<template>
  <div class="chat">
    <header class="bar">
      <span>{{ session.nickName }}（{{ session.dataScope === 'all' ? '全部数据' : '部门 ' + (session.deptIds || []).join(',') }}）</span>
      <el-button size="small" @click="$emit('logout')">退出</el-button>
    </header>

    <main class="body">
      <el-input v-model="question" placeholder="问点什么，例如：上个月库存周转率最差的五个物料"
                @keyup.enter="submit" />
      <el-button type="primary" :loading="loading" @click="submit">提问</el-button>

      <p v-if="error" class="error">{{ error }}</p>

      <div v-if="result">
        <p class="notes" v-for="note in result.notes" :key="note">口径：{{ note }}</p>

        <el-collapse v-if="result.sql">
          <el-collapse-item title="查看生成的 SQL" name="sql">
            <pre class="sql">{{ result.sql }}</pre>
          </el-collapse-item>
        </el-collapse>

        <el-alert v-if="result.error" type="error" :title="result.error" :closable="false" />

        <el-table v-if="result.rows?.length" :data="result.rows" border stripe max-height="420">
          <el-table-column v-for="col in result.columns" :key="col"
                           :prop="col" :label="col" />
        </el-table>
        <p v-else-if="!result.error" class="empty">没有查到数据</p>
      </div>
    </main>
  </div>
</template>

<script setup>
import { ref } from 'vue';
import { ask } from '../api';

const props = defineProps({ session: { type: Object, required: true } });
defineEmits(['logout']);

const question = ref('');
const loading = ref(false);
const error = ref('');
const result = ref(null);

async function submit() {
  if (!question.value.trim()) return;
  loading.value = true;
  error.value = '';
  result.value = null;
  try {
    result.value = await ask(props.session.token, question.value);
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
</script>

<style scoped>
.chat { display: flex; flex-direction: column; height: 100vh; }
.bar { display: flex; justify-content: space-between; align-items: center; padding: 12px 20px; border-bottom: 1px solid #eee; }
.body { padding: 20px; display: flex; flex-direction: column; gap: 12px; overflow: auto; }
.notes { color: #555; font-size: 12px; margin: 0; }
.sql { background: #f7f7f8; padding: 12px; border-radius: 8px; white-space: pre-wrap; word-break: break-all; }
.empty { color: #888; font-size: 13px; }
.error { color: #e8463a; font-size: 13px; margin: 0; }
</style>
```

`result.rows` 里数值可能来自 Python 的 `Decimal` 序列化，FastAPI 会转成字符串或数字；表格直接展示即可。

- [ ] **Step 3: 构建验证**

```bash
cd desktop && npm run build:renderer
```

期望：构建成功，无编译错误。

---

## Task 7: 后端容器化与全栈验收

**Files:**
- Create: `deploy/erp-admin.Dockerfile`
- Modify: `deploy/docker-compose.yml`
- Modify: `deploy/.env.example`

- [ ] **Step 1: 编写 Erp-admin 镜像**

`deploy/erp-admin.Dockerfile`：

```dockerfile
FROM maven:3.9-eclipse-temurin-17 AS build
WORKDIR /src
COPY erp ./erp
RUN mvn -f erp/pom.xml -q -DskipTests package

FROM eclipse-temurin:17-jre
WORKDIR /app
COPY --from=build /src/erp/erp-admin/target/erp-admin-1.0.0.jar app.jar
RUN useradd --create-home --shell /usr/sbin/nologin erp
USER erp
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
```

- [ ] **Step 2: 更新 compose**

在 `deploy/docker-compose.yml` 的 `services` 下追加：

```yaml
  erp-admin:
    build:
      context: ..
      dockerfile: deploy/erp-admin.Dockerfile
    container_name: erp-admin
    environment:
      DB_HOST: postgres
      DB_PORT: 5432
      DB_NAME: ${POSTGRES_DB}
      DB_USER: ${POSTGRES_USER}
      DB_PASSWORD: ${POSTGRES_PASSWORD}
      MQ_HOST: rabbitmq
      MQ_PORT: 5672
      MQ_USER: ${RABBITMQ_DEFAULT_USER}
      MQ_PASSWORD: ${RABBITMQ_PASSWORD}
      ERP_INTERNAL_TOKEN: ${ERP_INTERNAL_TOKEN}
      ERP_JWT_SECRET: ${ERP_JWT_SECRET}
      AGENT_SVC_URL: http://agent-svc:8000
    ports:
      - "127.0.0.1:8080:8080"
    depends_on:
      postgres:
        condition: service_healthy
      rabbitmq:
        condition: service_healthy
    restart: unless-stopped
```

同时把 `agent-svc` 的 `ERP_BASE_URL` 改为 `http://erp-admin:8080`（若尚未改）。

在 `deploy/.env.example` 追加：

```dotenv
ERP_JWT_SECRET=local-dev-secret-key-at-least-32-bytes-long
```

- [ ] **Step 3: 校验 compose**

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml config
```

期望：输出包含 `erp-admin`、`agent-svc`、`postgres`、`rabbitmq` 四个服务。

- [ ] **Step 4: 本地全链路验收（不依赖容器构建）**

容器镜像构建可能受网络限制，但本地链路必须验证。启动三个进程：

1. 中间件（已在运行）：

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d postgres rabbitmq
```

2. Java 后端：

```bash
mvn -f erp/pom.xml -q -DskipTests package
java -jar erp/erp-admin/target/erp-admin-1.0.0.jar
```

3. Python 服务：

```bash
python -m uvicorn app.main:app --app-dir agent-svc --port 8000
```

- [ ] **Step 5: 验证登录**

```bash
curl.exe -s -X POST http://127.0.0.1:8080/api/auth/login -H "Content-Type: application/json" -d "{\"username\":\"buyer\",\"password\":\"buyer123\"}"
```

期望：返回 `token`、`dataScope` 为 `dept`、`deptIds` 为 `[1,2]`。**贴出完整返回体。**

- [ ] **Step 6: 验证全链路提问**

取出上一步的 token，执行：

```bash
curl.exe -s -X POST http://127.0.0.1:8080/api/agent/chat -H "Content-Type: application/json" -H "Authorization: Bearer <token>" -d "{\"question\":\"库存有多少\"}"
```

期望：返回体里有 `sql`、`columns`、`rows`。若未配置 LLM，会走 FakeLLM 返回 `SELECT 1`，重点看链路是否打通。

- [ ] **Step 7: 验证 Python 拒绝外部直连**

```bash
curl.exe -s -o NUL -w "%{http_code}" -X POST http://127.0.0.1:8000/chat -H "Content-Type: application/json" -d "{\"question\":\"库存有多少\"}"
```

期望：`403`。**这一条证明 M1-A 的越权洞已堵上。**

- [ ] **Step 8: 验证两个账号的数据权限差异**

分别用 `admin`（data_scope=1）与 `buyer`（data_scope=2, deptIds=[1,2]）登录并调用提问接口，检查 Java 转发给 Python 的 payload。若无日志，可在 `AgentChatController` 临时打印 payload，验证后移除。期望：`admin` 的 `dept_ids` 为 `null` 且 `data_scope` 为 `all`；`buyer` 为 `[1,2]` 与 `dept`。

---

## 验收清单

- [ ] 两个种子账号可登录，BCrypt 校验通过
- [ ] JWT 签发与校验：正常解析、篡改被拒、乱码被拒
- [ ] `buyer` 解析出 `deptIds=[1,2]`、`dataScope=dept`；`admin` 为 `all`
- [ ] `/api/agent/chat` 未登录返回 401
- [ ] BFF 转发时注入内部令牌与 principal，并写入 `agent_run` / `agent_tool_call`
- [ ] 直接访问 Python `/chat` 无令牌返回 403
- [ ] Electron 能加载 Vue 页面，登录后进入对话页
- [ ] 对话页展示 SQL（可折叠）、结果表格、口径说明
- [ ] `npm run build:renderer` 成功
- [ ] `docker compose config` 包含四个服务
- [ ] 全量 Java 与 Python 测试通过

---

## 后续

- **M2**：MCP Server（能力出口 + 扩展契约）
- **M3**：异常巡检归因（RabbitMQ + 规则筛 + LangGraph 子图 + 制度 MCP Client）
- **M7**：Electron 系统通知、本地文件与打印、离线降级

本阶段刻意未做：

1. **RuoYi 的菜单、字典、代码生成**（ADR-004 的代价，接受）。
2. **Electron 系统通知与离线降级**（M7）。
3. **刷新令牌与登出黑名单**（8 小时有效期对本项目够用）。
