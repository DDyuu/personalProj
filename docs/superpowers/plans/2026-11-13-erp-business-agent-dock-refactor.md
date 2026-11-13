# ERP 业务主体 + 右侧 Agent 停靠栏 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把桌面端从「7 个 AI 页签」重构为「中间传统 ERP 业务 + 右侧常驻 Agent 停靠栏」，并补齐支撑业务界面所需的查询与新建 API。

**Architecture:** 后端沿用现有分层——Controller 放 `erp-admin`（取 `LoginUser` 与数据权限），查询/写入服务放领域模块（`erp-trade` / `erp-stock` / `erp-base`），服务只接收 `deptIds`、`userId` 等原始参数。前端沿用单壳 + 局部队列：`App.vue` 负责三栏布局与全屏弹层，新增 `workbenchState.js` 收敛两个微状态（业务导航焦点、Agent 停靠栏），不引入路由与状态管理框架。

**Tech Stack:** Java 17、Spring Boot 3.3.5、JdbcTemplate、JUnit 5 + Mockito + MockMvc；Vue 3、Element Plus、Vite。

**约束：** 项目约定不自动提交 git。本计划的每个任务以「运行验证命令」作为检查点，由用户审核后决定是否提交，不执行 `git commit`。

---

## 文件结构

**后端新增**

```
erp/erp-base/src/main/java/com/erp/base/master/MasterDataQueryService.java
erp/erp-trade/src/main/java/com/erp/trade/po/PoQueryService.java
erp/erp-trade/src/main/java/com/erp/trade/grn/GrnQueryService.java
erp/erp-stock/src/main/java/com/erp/stock/query/StockQueryService.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizScopeSupport.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizExceptionHandler.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizPurchaseController.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizReceiptController.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizStockController.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizMasterDataController.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizWorkbenchController.java
erp/erp-admin/src/main/java/com/erp/admin/biz/BizWorkbenchService.java
```

**前端新增**

```
desktop/src/workbenchState.js
desktop/src/components/AgentDock.vue
desktop/src/components/CreatePurchaseOrderDialog.vue
desktop/src/components/CreateReceiptDialog.vue
desktop/src/views/WorkbenchView.vue
desktop/src/views/PurchaseOrderView.vue
desktop/src/views/ReceiptView.vue
desktop/src/views/InventoryView.vue
```

**修改**

```
erp/erp-base/pom.xml
desktop/src/api.js
desktop/src/App.vue
desktop/src/styles/theme.css
desktop/src/views/ApView.vue
desktop/src/views/ChatView.vue
desktop/src/views/AssistantView.vue
desktop/src/views/TrackView.vue
README.md
docs/architecture.md
```

**职责边界**

| 文件 | 只做一件事 |
|---|---|
| `PoQueryService` | 采购单列表、详情、新建；含筛选 SQL 拼装 |
| `GrnQueryService` | 收货单列表、详情、从采购单生成草稿 |
| `StockQueryService` | 批次、流水、汇总三组只读查询 |
| `MasterDataQueryService` | 供应商 / 仓库 / 物料下拉 |
| `BizWorkbenchService` | 跨模块 KPI 与待办聚合（只读视图） |
| `BizScopeSupport` | 当前用户解析与数据范围换算 |
| `BizExceptionHandler` | 只对 `com.erp.admin.biz` 生效的异常→状态码映射 |
| `workbenchState.js` | 业务页签焦点 + Agent 停靠栏状态 |

---

## Task 1: 基线验证与后端共享支撑

**Files:**
- Create: `erp/erp-admin/src/main/java/com/erp/admin/biz/BizScopeSupport.java`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/biz/BizExceptionHandler.java`

- [ ] **Step 1: 确认基线通过**

Run: `mvn -f erp/pom.xml -q test`
Expected: BUILD SUCCESS（现有 127 个用例全绿）

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`，无报错

- [ ] **Step 2: 写用户解析与数据范围支撑**

```java
package com.erp.admin.biz;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;

@Component
public class BizScopeSupport {

    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;

    public BizScopeSupport(DataScopeResolver dataScopeResolver, UserMapper userMapper) {
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
    }

    public LoginUser currentUser(Authentication authentication) {
        if (authentication == null || authentication.getPrincipal() == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录");
        }
        Long userId = (Long) authentication.getPrincipal();
        Map<String, Object> row = userMapper.findById(userId);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户不存在");
        }
        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        return dataScopeResolver.resolve(userId,
                String.valueOf(row.get("user_name")),
                String.valueOf(row.get("nick_name")), deptId);
    }

    /** all -> null（不加谓词）；dept -> deptIds（可能为空，服务层需按拒绝处理）。 */
    public List<Long> scope(LoginUser user) {
        return "all".equals(user.dataScope()) ? null : user.deptIds();
    }
}
```

- [ ] **Step 3: 写异常映射**

```java
package com.erp.admin.biz;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

import java.util.Map;
import java.util.NoSuchElementException;

@RestControllerAdvice(basePackages = "com.erp.admin.biz")
public class BizExceptionHandler {

    @ExceptionHandler(NoSuchElementException.class)
    public ResponseEntity<Map<String, String>> notFound(NoSuchElementException e) {
        return body(HttpStatus.NOT_FOUND, e, "资源不存在");
    }

    @ExceptionHandler(IllegalStateException.class)
    public ResponseEntity<Map<String, String>> conflict(IllegalStateException e) {
        return body(HttpStatus.CONFLICT, e, "当前状态不允许该操作");
    }

    @ExceptionHandler(IllegalArgumentException.class)
    public ResponseEntity<Map<String, String>> unprocessable(IllegalArgumentException e) {
        return body(HttpStatus.UNPROCESSABLE_ENTITY, e, "参数校验失败");
    }

    private static ResponseEntity<Map<String, String>> body(HttpStatus status,
                                                            RuntimeException e,
                                                            String fallback) {
        String message = e.getMessage() == null || e.getMessage().isBlank()
                ? fallback : e.getMessage();
        return ResponseEntity.status(status).body(Map.of("message", message));
    }
}
```

- [ ] **Step 4: 编译验证**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am -DskipTests package`
Expected: BUILD SUCCESS

---

## Task 2: 采购单查询服务

**Files:**
- Create: `erp/erp-trade/src/main/java/com/erp/trade/po/PoQueryService.java`
- Test: `erp/erp-trade/src/test/java/com/erp/trade/po/PoQueryServiceTest.java`

- [ ] **Step 1: 写失败测试（筛选条件 + 空部门拒绝 + 详情映射）**

```java
package com.erp.trade.po;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class PoQueryServiceTest {

    private JdbcTemplate jdbc;
    private PoQueryService service;

    @BeforeEach
    void setUp() {
        jdbc = mock(JdbcTemplate.class);
        service = new PoQueryService(jdbc);
    }

    @Test
    void shouldReturnEmptyPageWhenDeptScopeIsEmpty() {
        PoQueryService.Page<PoQueryService.PoRow> page =
                service.list(null, null, null, 50, 0, List.of());

        assertThat(page.items()).isEmpty();
        assertThat(page.total()).isZero();
    }

    @Test
    void shouldBuildStatusKeywordAndScopeFilters() {
        PoQueryService.Filter filter = PoQueryService.buildFilter(
                "APPROVED", "PO-2024", "S001", List.of(2L, 3L));

        assertThat(filter.sql())
                .contains("AND o.status = ?")
                .contains("AND (o.po_no ILIKE ? OR s.name ILIKE ?)")
                .contains("AND s.code = ?")
                .contains("AND o.dept_id IN (?,?)");
        assertThat(filter.args())
                .containsExactly("APPROVED", "%PO-2024%", "%PO-2024%", "S001", 2L, 3L);
    }

    @Test
    void shouldThrowNotFoundWhenScopeIsEmptyOnDetail() {
        assertThatThrownBy(() -> service.detail(1L, List.of()))
                .isInstanceOf(NoSuchElementException.class)
                .hasMessage("采购单不存在");
    }

}
```

> 说明：只测试「空部门拒绝、筛选拼装、详情 404」三条稳定行为；行映射由 Controller 的 JSON 断言与端到端验收覆盖，避免 mock `ResultSet` 带来的脆弱测试。

- [ ] **Step 2: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-trade -am "-Dtest=PoQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 编译失败，提示找不到 `PoQueryService`

- [ ] **Step 3: 实现服务**

```java
package com.erp.trade.po;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;

@Service
public class PoQueryService {

    private static final DateTimeFormatter DAY = DateTimeFormatter.BASIC_ISO_DATE;

    private final JdbcTemplate jdbc;

    public PoQueryService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public record PoRow(long id, String poNo, String supplierCode, String supplierName,
                        LocalDate orderDate, LocalDate expectedDate, String status,
                        int lineCount, BigDecimal totalQty, BigDecimal receivedQty,
                        BigDecimal totalAmount, boolean createdByAgent) {
    }

    public record PoLineRow(long id, int lineNo, String materialCode, String materialName,
                            String spec, String unit, BigDecimal qty, BigDecimal receivedQty,
                            BigDecimal openQty, BigDecimal unitPrice, BigDecimal amount) {
    }

    public record ReceiptRef(long id, String grnNo, LocalDate receiptDate,
                             String warehouseName, String status, BigDecimal receivedQty) {
    }

    public record PoDetail(PoRow head, List<PoLineRow> lines, List<ReceiptRef> receipts) {
    }

    public record CreatePoLine(long materialId, BigDecimal qty, BigDecimal unitPrice) {
    }

    public record CreatePoRequest(long supplierId, LocalDate orderDate, LocalDate expectedDate,
                                  List<CreatePoLine> lines) {
    }

    public record Page<T>(List<T> items, long total) {
    }

    public record Filter(String sql, List<Object> args) {
    }

    private static final String HEAD_SELECT = """
            SELECT o.id, o.po_no, s.code AS supplier_code, s.name AS supplier_name,
                   o.order_date, o.expected_date, o.status, o.total_amount, o.created_by_agent,
                   (SELECT count(*) FROM erp.po_line l WHERE l.po_id = o.id) AS line_count,
                   (SELECT coalesce(sum(l.qty), 0) FROM erp.po_line l
                     WHERE l.po_id = o.id) AS total_qty,
                   (SELECT coalesce(sum(l.received_qty), 0) FROM erp.po_line l
                     WHERE l.po_id = o.id) AS received_qty
            FROM erp.po_order o
            JOIN erp.md_supplier s ON s.id = o.supplier_id
            """;

    private static final RowMapper<PoRow> HEAD_MAPPER = (rs, i) -> new PoRow(
            rs.getLong("id"),
            rs.getString("po_no"),
            rs.getString("supplier_code"),
            rs.getString("supplier_name"),
            rs.getObject("order_date", LocalDate.class),
            rs.getObject("expected_date", LocalDate.class),
            rs.getString("status"),
            rs.getInt("line_count"),
            rs.getBigDecimal("total_qty"),
            rs.getBigDecimal("received_qty"),
            rs.getBigDecimal("total_amount"),
            rs.getBoolean("created_by_agent"));

    public Page<PoRow> list(String status, String keyword, String supplierCode,
                            int limit, int offset, List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return new Page<>(List.of(), 0);
        }
        int safeLimit = Math.max(1, Math.min(limit, 200));
        int safeOffset = Math.max(0, offset);

        Filter filter = buildFilter(status, keyword, supplierCode, deptIds);
        Long total = jdbc.queryForObject(
                "SELECT count(*) FROM erp.po_order o "
                        + "JOIN erp.md_supplier s ON s.id = o.supplier_id" + filter.sql(),
                Long.class, filter.args().toArray());

        List<Object> pageArgs = new ArrayList<>(filter.args());
        pageArgs.add(safeLimit);
        pageArgs.add(safeOffset);
        List<PoRow> items = jdbc.query(
                HEAD_SELECT + filter.sql()
                        + " ORDER BY o.order_date DESC, o.id DESC LIMIT ? OFFSET ?",
                HEAD_MAPPER, pageArgs.toArray());
        return new Page<>(items, total == null ? 0 : total);
    }

    public static Filter buildFilter(String status, String keyword, String supplierCode,
                                     List<Long> deptIds) {
        StringBuilder sql = new StringBuilder(" WHERE 1 = 1");
        List<Object> args = new ArrayList<>();
        if (status != null && !status.isBlank()) {
            sql.append(" AND o.status = ?");
            args.add(status);
        }
        if (keyword != null && !keyword.isBlank()) {
            sql.append(" AND (o.po_no ILIKE ? OR s.name ILIKE ?)");
            String like = "%" + keyword.trim() + "%";
            args.add(like);
            args.add(like);
        }
        if (supplierCode != null && !supplierCode.isBlank()) {
            sql.append(" AND s.code = ?");
            args.add(supplierCode);
        }
        if (deptIds != null) {
            sql.append(" AND o.dept_id IN (")
                    .append(String.join(",", Collections.nCopies(deptIds.size(), "?")))
                    .append(")");
            args.addAll(deptIds);
        }
        return new Filter(sql.toString(), args);
    }

    public PoDetail detail(long id, List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            throw new NoSuchElementException("采购单不存在");
        }
        Filter filter = buildFilter(null, null, null, deptIds);
        List<Object> args = new ArrayList<>();
        args.add(id);
        args.addAll(filter.args());
        List<PoRow> heads = jdbc.query(
                HEAD_SELECT + " WHERE o.id = ?" + filter.sql().replace(" WHERE 1 = 1", ""),
                HEAD_MAPPER, args.toArray());
        if (heads.isEmpty()) {
            throw new NoSuchElementException("采购单不存在");
        }
        return new PoDetail(heads.get(0), lines(id), receipts(id));
    }

    private List<PoLineRow> lines(long poId) {
        return jdbc.query("""
                SELECT l.id, l.line_no, m.code AS material_code, m.name AS material_name,
                       m.spec, m.unit, l.qty, l.received_qty,
                       (l.qty - l.received_qty) AS open_qty, l.unit_price, l.amount
                FROM erp.po_line l
                JOIN erp.md_material m ON m.id = l.material_id
                WHERE l.po_id = ?
                ORDER BY l.line_no
                """, (rs, i) -> new PoLineRow(
                rs.getLong("id"),
                rs.getInt("line_no"),
                rs.getString("material_code"),
                rs.getString("material_name"),
                rs.getString("spec"),
                rs.getString("unit"),
                rs.getBigDecimal("qty"),
                rs.getBigDecimal("received_qty"),
                rs.getBigDecimal("open_qty"),
                rs.getBigDecimal("unit_price"),
                rs.getBigDecimal("amount")), poId);
    }

    private List<ReceiptRef> receipts(long poId) {
        return jdbc.query("""
                SELECT r.id, r.grn_no, r.receipt_date, w.name AS warehouse_name, r.status,
                       coalesce((SELECT sum(gl.qty) FROM erp.grn_line gl
                                  WHERE gl.grn_id = r.id), 0) AS received_qty
                FROM erp.grn_receipt r
                JOIN erp.md_warehouse w ON w.id = r.warehouse_id
                WHERE r.po_id = ?
                ORDER BY r.receipt_date DESC, r.id DESC
                """, (rs, i) -> new ReceiptRef(
                rs.getLong("id"),
                rs.getString("grn_no"),
                rs.getObject("receipt_date", LocalDate.class),
                rs.getString("warehouse_name"),
                rs.getString("status"),
                rs.getBigDecimal("received_qty")), poId);
    }
}
```

> 注意：`detail` 里用 `filter.sql().replace(" WHERE 1 = 1", "")` 把公共条件拼到 `o.id = ?` 之后，避免重复 `WHERE`。`buildFilter` 的返回结构被测试直接断言，改动时同步改测试。

- [ ] **Step 4: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-trade -am "-Dtest=PoQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS，3 个用例通过

---

## Task 3: 采购单只读端点

**Files:**
- Create: `erp/erp-admin/src/main/java/com/erp/admin/biz/BizPurchaseController.java`
- Test: `erp/erp-admin/src/test/java/com/erp/admin/biz/BizPurchaseControllerTest.java`

- [ ] **Step 1: 写失败测试**

```java
package com.erp.admin.biz;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import com.erp.trade.grn.GrnQueryService;
import com.erp.trade.po.PoQueryService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = BizPurchaseController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class, BizScopeSupport.class, BizExceptionHandler.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class BizPurchaseControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean private JwtService jwtService;
    @MockBean private PoQueryService poQueryService;
    @MockBean private GrnQueryService grnQueryService;
    @MockBean private DataScopeResolver dataScopeResolver;
    @MockBean private UserMapper userMapper;

    private void loginAs(String scope, List<Long> deptIds) {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(eq(7L), eq("buyer"), eq("采购员"), eq(2L)))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, deptIds, scope));
    }

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(get("/api/biz/purchase-orders"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldPassDeptScopeToService() throws Exception {
        loginAs("dept", List.of(2L));
        when(poQueryService.list(isNull(), isNull(), isNull(), eq(50), eq(0), eq(List.of(2L))))
                .thenReturn(new PoQueryService.Page<>(List.of(
                        new PoQueryService.PoRow(9L, "PO-1", "S001", "供应商A",
                                LocalDate.of(2024, 1, 1), null, "APPROVED", 1,
                                BigDecimal.TEN, BigDecimal.ZERO, new BigDecimal("100"), false)), 1));

        mockMvc.perform(get("/api/biz/purchase-orders")
                        .with(authentication(
                                new org.springframework.security.authentication
                                        .UsernamePasswordAuthenticationToken(7L, null, List.of()))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.total").value(1))
                .andExpect(jsonPath("$.items[0].poNo").value("PO-1"));

        verify(poQueryService).list(null, null, null, 50, 0, List.of(2L));
    }
}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizPurchaseControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 编译失败，找不到 `BizPurchaseController`

- [ ] **Step 3: 实现 Controller（只读部分）**

```java
package com.erp.admin.biz;

import com.erp.admin.security.LoginUser;
import com.erp.trade.grn.GrnQueryService;
import com.erp.trade.po.PoQueryService;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/biz/purchase-orders")
public class BizPurchaseController {

    private final PoQueryService poQueryService;
    private final GrnQueryService grnQueryService;
    private final BizScopeSupport scopeSupport;

    public BizPurchaseController(PoQueryService poQueryService,
                                 GrnQueryService grnQueryService,
                                 BizScopeSupport scopeSupport) {
        this.poQueryService = poQueryService;
        this.grnQueryService = grnQueryService;
        this.scopeSupport = scopeSupport;
    }

    @GetMapping("")
    public Map<String, Object> list(@RequestParam(required = false) String status,
                                    @RequestParam(required = false) String keyword,
                                    @RequestParam(required = false) String supplierCode,
                                    @RequestParam(defaultValue = "50") int limit,
                                    @RequestParam(defaultValue = "0") int offset,
                                    Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        PoQueryService.Page<PoQueryService.PoRow> page = poQueryService.list(
                status, keyword, supplierCode, limit, offset, scopeSupport.scope(user));
        return Map.of("items", page.items(), "total", page.total());
    }

    @GetMapping("/{id}")
    public PoQueryService.PoDetail detail(@PathVariable("id") long id,
                                          Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return poQueryService.detail(id, scopeSupport.scope(user));
    }
}
```

- [ ] **Step 4: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizPurchaseControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS，2 个用例通过

---

## Task 4: 收货单查询服务

**Files:**
- Create: `erp/erp-trade/src/main/java/com/erp/trade/grn/GrnQueryService.java`
- Test: `erp/erp-trade/src/test/java/com/erp/trade/grn/GrnQueryServiceTest.java`

- [ ] **Step 1: 写失败测试**

```java
package com.erp.trade.grn;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;

import java.util.List;
import java.util.NoSuchElementException;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;

class GrnQueryServiceTest {

    private JdbcTemplate jdbc;
    private GrnQueryService service;

    @BeforeEach
    void setUp() {
        jdbc = mock(JdbcTemplate.class);
        service = new GrnQueryService(jdbc);
    }

    @Test
    void shouldReturnEmptyPageWhenDeptScopeIsEmpty() {
        GrnQueryService.Page<GrnQueryService.GrnRow> page =
                service.list(null, null, 50, 0, List.of());

        assertThat(page.items()).isEmpty();
        assertThat(page.total()).isZero();
    }

    @Test
    void shouldRejectDetailWhenScopeIsEmpty() {
        assertThatThrownBy(() -> service.detail(1L, List.of()))
                .isInstanceOf(NoSuchElementException.class)
                .hasMessage("收货单不存在");
    }

    @Test
    void shouldBuildFilterWithKeywordAndScope() {
        GrnQueryService.Filter filter = GrnQueryService.buildFilter("DRAFT", "GRN-1", List.of(2L));

        assertThat(filter.sql())
                .contains("AND r.status = ?")
                .contains("AND (r.grn_no ILIKE ? OR o.po_no ILIKE ? OR s.name ILIKE ?)")
                .contains("AND r.dept_id IN (?)");
        assertThat(filter.args()).containsExactly("DRAFT", "%GRN-1%", "%GRN-1%", "%GRN-1%", 2L);
    }
}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-trade -am "-Dtest=GrnQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 编译失败，找不到 `GrnQueryService`

- [ ] **Step 3: 实现服务**

```java
package com.erp.trade.grn;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.NoSuchElementException;

@Service
public class GrnQueryService {

    private final JdbcTemplate jdbc;

    public GrnQueryService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public record GrnRow(long id, String grnNo, String poNo, String supplierName,
                         LocalDate receiptDate, String warehouseName, String status,
                         BigDecimal receivedQty, BigDecimal receivedAmount,
                         boolean createdByAgent) {
    }

    public record GrnLineRow(long id, long poLineId, String materialCode, String materialName,
                             String unit, BigDecimal qty, String batchNo,
                             BigDecimal unitPrice, BigDecimal amount) {
    }

    public record GrnDetail(GrnRow head, List<GrnLineRow> lines) {
    }

    public record Page<T>(List<T> items, long total) {
    }

    public record Filter(String sql, List<Object> args) {
    }

    private static final String HEAD_SELECT = """
            SELECT r.id, r.grn_no, o.po_no, s.name AS supplier_name, r.receipt_date,
                   w.name AS warehouse_name, r.status, r.created_by_agent,
                   coalesce((SELECT sum(gl.qty) FROM erp.grn_line gl
                              WHERE gl.grn_id = r.id), 0) AS received_qty,
                   coalesce((SELECT sum(gl.qty * gl.unit_price) FROM erp.grn_line gl
                              WHERE gl.grn_id = r.id), 0) AS received_amount
            FROM erp.grn_receipt r
            JOIN erp.po_order o ON o.id = r.po_id
            JOIN erp.md_supplier s ON s.id = o.supplier_id
            JOIN erp.md_warehouse w ON w.id = r.warehouse_id
            """;

    private static final RowMapper<GrnRow> HEAD_MAPPER = (rs, i) -> new GrnRow(
            rs.getLong("id"),
            rs.getString("grn_no"),
            rs.getString("po_no"),
            rs.getString("supplier_name"),
            rs.getObject("receipt_date", LocalDate.class),
            rs.getString("warehouse_name"),
            rs.getString("status"),
            rs.getBigDecimal("received_qty"),
            rs.getBigDecimal("received_amount"),
            rs.getBoolean("created_by_agent"));

    public Page<GrnRow> list(String status, String keyword, int limit, int offset,
                             List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return new Page<>(List.of(), 0);
        }
        int safeLimit = Math.max(1, Math.min(limit, 200));
        int safeOffset = Math.max(0, offset);
        Filter filter = buildFilter(status, keyword, deptIds);

        Long total = jdbc.queryForObject(
                "SELECT count(*) FROM erp.grn_receipt r "
                        + "JOIN erp.po_order o ON o.id = r.po_id "
                        + "JOIN erp.md_supplier s ON s.id = o.supplier_id" + filter.sql(),
                Long.class, filter.args().toArray());

        List<Object> pageArgs = new ArrayList<>(filter.args());
        pageArgs.add(safeLimit);
        pageArgs.add(safeOffset);
        List<GrnRow> items = jdbc.query(
                HEAD_SELECT + filter.sql()
                        + " ORDER BY r.receipt_date DESC, r.id DESC LIMIT ? OFFSET ?",
                HEAD_MAPPER, pageArgs.toArray());
        return new Page<>(items, total == null ? 0 : total);
    }

    public static Filter buildFilter(String status, String keyword, List<Long> deptIds) {
        StringBuilder sql = new StringBuilder(" WHERE 1 = 1");
        List<Object> args = new ArrayList<>();
        if (status != null && !status.isBlank()) {
            sql.append(" AND r.status = ?");
            args.add(status);
        }
        if (keyword != null && !keyword.isBlank()) {
            sql.append(" AND (r.grn_no ILIKE ? OR o.po_no ILIKE ? OR s.name ILIKE ?)");
            String like = "%" + keyword.trim() + "%";
            args.add(like);
            args.add(like);
            args.add(like);
        }
        if (deptIds != null) {
            sql.append(" AND r.dept_id IN (")
                    .append(String.join(",", Collections.nCopies(deptIds.size(), "?")))
                    .append(")");
            args.addAll(deptIds);
        }
        return new Filter(sql.toString(), args);
    }

    public GrnDetail detail(long id, List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            throw new NoSuchElementException("收货单不存在");
        }
        Filter filter = buildFilter(null, null, deptIds);
        List<Object> args = new ArrayList<>();
        args.add(id);
        args.addAll(filter.args());
        List<GrnRow> heads = jdbc.query(
                HEAD_SELECT + " WHERE r.id = ?" + filter.sql().replace(" WHERE 1 = 1", ""),
                HEAD_MAPPER, args.toArray());
        if (heads.isEmpty()) {
            throw new NoSuchElementException("收货单不存在");
        }
        return new GrnDetail(heads.get(0), lines(id));
    }

    private List<GrnLineRow> lines(long grnId) {
        return jdbc.query("""
                SELECT gl.id, gl.po_line_id, m.code AS material_code, m.name AS material_name,
                       m.unit, gl.qty, gl.batch_no, gl.unit_price,
                       round(gl.qty * gl.unit_price, 2) AS amount
                FROM erp.grn_line gl
                JOIN erp.md_material m ON m.id = gl.material_id
                WHERE gl.grn_id = ?
                ORDER BY gl.id
                """, (rs, i) -> new GrnLineRow(
                rs.getLong("id"),
                rs.getLong("po_line_id"),
                rs.getString("material_code"),
                rs.getString("material_name"),
                rs.getString("unit"),
                rs.getBigDecimal("qty"),
                rs.getString("batch_no"),
                rs.getBigDecimal("unit_price"),
                rs.getBigDecimal("amount")), grnId);
    }
}
```

- [ ] **Step 4: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-trade -am "-Dtest=GrnQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS，3 个用例通过

---

## Task 5: 收货单只读端点

**Files:**
- Create: `erp/erp-admin/src/main/java/com/erp/admin/biz/BizReceiptController.java`
- Test: `erp/erp-admin/src/test/java/com/erp/admin/biz/BizReceiptControllerTest.java`

- [ ] **Step 1: 写失败测试**

```java
package com.erp.admin.biz;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import com.erp.trade.grn.GrnQueryService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = BizReceiptController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class, BizScopeSupport.class, BizExceptionHandler.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class BizReceiptControllerTest {

    @Autowired private MockMvc mockMvc;
    @MockBean private JwtService jwtService;
    @MockBean private GrnQueryService grnQueryService;
    @MockBean private DataScopeResolver dataScopeResolver;
    @MockBean private UserMapper userMapper;

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(get("/api/biz/receipts"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldReturnEmptyItemsForDeptUserWithNoDept() throws Exception {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(eq(7L), eq("buyer"), eq("采购员"), eq(2L)))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, List.of(), "dept"));
        when(grnQueryService.list(eq(null), eq(null), eq(50), eq(0), anyList()))
                .thenReturn(new GrnQueryService.Page<>(List.of(), 0));

        mockMvc.perform(get("/api/biz/receipts")
                        .with(authentication(new UsernamePasswordAuthenticationToken(7L, null, List.of()))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.total").value(0))
                .andExpect(jsonPath("$.items").isEmpty());
    }
}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizReceiptControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 编译失败

- [ ] **Step 3: 实现 Controller**

```java
package com.erp.admin.biz;

import com.erp.admin.security.LoginUser;
import com.erp.trade.grn.GrnQueryService;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/biz/receipts")
public class BizReceiptController {

    private final GrnQueryService grnQueryService;
    private final BizScopeSupport scopeSupport;

    public BizReceiptController(GrnQueryService grnQueryService, BizScopeSupport scopeSupport) {
        this.grnQueryService = grnQueryService;
        this.scopeSupport = scopeSupport;
    }

    @GetMapping("")
    public Map<String, Object> list(@RequestParam(value = "status", required = false) String status,
                                    @RequestParam(value = "keyword", required = false) String keyword,
                                    @RequestParam(value = "limit", defaultValue = "50") int limit,
                                    @RequestParam(value = "offset", defaultValue = "0") int offset,
                                    Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        GrnQueryService.Page<GrnQueryService.GrnRow> page = grnQueryService.list(
                status, keyword, limit, offset, scopeSupport.scope(user));
        return Map.of("items", page.items(), "total", page.total());
    }

    @GetMapping("/{id}")
    public GrnQueryService.GrnDetail detail(@PathVariable("id") long id,
                                            Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return grnQueryService.detail(id, scopeSupport.scope(user));
    }
}
```

- [ ] **Step 4: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizReceiptControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS

---

## Task 6: 库存查询服务

**Files:**
- Create: `erp/erp-stock/src/main/java/com/erp/stock/query/StockQueryService.java`
- Test: `erp/erp-stock/src/test/java/com/erp/stock/query/StockQueryServiceTest.java`

- [ ] **Step 1: 写失败测试**

```java
package com.erp.stock.query;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class StockQueryServiceTest {

    private JdbcTemplate jdbc;
    private StockQueryService service;

    @BeforeEach
    void setUp() {
        jdbc = mock(JdbcTemplate.class);
        service = new StockQueryService(jdbc);
    }

    @Test
    void shouldReturnEmptyBatchesWhenDeptScopeIsEmpty() {
        assertThat(service.batches(null, null, 100, List.of())).isEmpty();
    }

    @Test
    void shouldTreatAge180AsSlowMoving() {
        assertThat(StockQueryService.isSlowMoving(179)).isFalse();
        assertThat(StockQueryService.isSlowMoving(180)).isTrue();
    }

    @Test
    void shouldBuildBatchFilter() {
        StockQueryService.Filter filter =
                StockQueryService.batchFilter("M001", "WH01", List.of(2L));

        assertThat(filter.sql())
                .contains("AND (m.code ILIKE ? OR m.name ILIKE ?)")
                .contains("AND w.code = ?")
                .contains("AND w.dept_id IN (?)");
        assertThat(filter.args()).containsExactly("%M001%", "%M001%", "WH01", 2L);
    }
}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-stock -am "-Dtest=StockQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 编译失败

- [ ] **Step 3: 实现服务**

```java
package com.erp.stock.query;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

@Service
public class StockQueryService {

    private final JdbcTemplate jdbc;

    public StockQueryService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public record BatchRow(long id, String materialCode, String materialName, String spec,
                           String unit, String warehouseCode, String warehouseName,
                           String batchNo, BigDecimal qtyOnHand, BigDecimal unitCost,
                           BigDecimal amount, LocalDate inDate, int ageDays,
                           LocalDate lastMoveDate) {
    }

    public record MovementRow(long id, OffsetDateTime occurredAt, String materialCode,
                              String materialName, String warehouseName, String moveType,
                              BigDecimal qty, BigDecimal unitCost, BigDecimal amount,
                              String refType, Long refId) {
    }

    public record WarehouseSummary(String warehouseCode, String warehouseName,
                                   BigDecimal qty, BigDecimal amount) {
    }

    public record StockSummary(int batchCount, int materialCount, BigDecimal totalQty,
                               BigDecimal totalAmount, int slowMovingCount,
                               List<WarehouseSummary> warehouses) {
    }

    public record Filter(String sql, List<Object> args) {
    }

    public static boolean isSlowMoving(int ageDays) {
        return ageDays >= 180;
    }

    public static Filter batchFilter(String keyword, String warehouseCode, List<Long> deptIds) {
        StringBuilder sql = new StringBuilder(" WHERE b.qty_on_hand > 0");
        List<Object> args = new ArrayList<>();
        if (keyword != null && !keyword.isBlank()) {
            sql.append(" AND (m.code ILIKE ? OR m.name ILIKE ?)");
            String like = "%" + keyword.trim() + "%";
            args.add(like);
            args.add(like);
        }
        if (warehouseCode != null && !warehouseCode.isBlank()) {
            sql.append(" AND w.code = ?");
            args.add(warehouseCode);
        }
        appendDept(sql, args, deptIds);
        return new Filter(sql.toString(), args);
    }

    private static void appendDept(StringBuilder sql, List<Object> args, List<Long> deptIds) {
        if (deptIds != null) {
            sql.append(" AND w.dept_id IN (")
                    .append(String.join(",", Collections.nCopies(deptIds.size(), "?")))
                    .append(")");
            args.addAll(deptIds);
        }
    }

    public List<BatchRow> batches(String keyword, String warehouseCode, int limit,
                                  List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return List.of();
        }
        int safeLimit = Math.max(1, Math.min(limit, 300));
        Filter filter = batchFilter(keyword, warehouseCode, deptIds);
        List<Object> args = new ArrayList<>(filter.args());
        args.add(safeLimit);
        return jdbc.query("""
                SELECT b.id, m.code AS material_code, m.name AS material_name, m.spec, m.unit,
                       w.code AS warehouse_code, w.name AS warehouse_name, b.batch_no,
                       b.qty_on_hand, b.unit_cost, round(b.qty_on_hand * b.unit_cost, 2) AS amount,
                       b.in_date, (current_date - b.in_date) AS age_days, b.last_move_date
                FROM erp.st_batch b
                JOIN erp.md_material m ON m.id = b.material_id
                JOIN erp.md_warehouse w ON w.id = b.warehouse_id
                """ + filter.sql() + " ORDER BY amount DESC, b.id LIMIT ?",
                (rs, i) -> new BatchRow(
                        rs.getLong("id"),
                        rs.getString("material_code"),
                        rs.getString("material_name"),
                        rs.getString("spec"),
                        rs.getString("unit"),
                        rs.getString("warehouse_code"),
                        rs.getString("warehouse_name"),
                        rs.getString("batch_no"),
                        rs.getBigDecimal("qty_on_hand"),
                        rs.getBigDecimal("unit_cost"),
                        rs.getBigDecimal("amount"),
                        rs.getObject("in_date", LocalDate.class),
                        rs.getInt("age_days"),
                        rs.getObject("last_move_date", LocalDate.class)),
                args.toArray());
    }

    public List<MovementRow> movements(String keyword, String moveType, int limit,
                                       List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return List.of();
        }
        int safeLimit = Math.max(1, Math.min(limit, 300));
        StringBuilder sql = new StringBuilder("""
                SELECT mv.id, mv.occurred_at, m.code AS material_code, m.name AS material_name,
                       w.name AS warehouse_name, mv.move_type, mv.qty, mv.unit_cost,
                       round(mv.qty * mv.unit_cost, 2) AS amount, mv.ref_type, mv.ref_id
                FROM erp.st_movement mv
                JOIN erp.md_material m ON m.id = mv.material_id
                LEFT JOIN erp.st_batch b ON b.id = mv.batch_id
                LEFT JOIN erp.md_warehouse w ON w.id = b.warehouse_id
                WHERE 1 = 1
                """);
        List<Object> args = new ArrayList<>();
        if (keyword != null && !keyword.isBlank()) {
            sql.append(" AND (m.code ILIKE ? OR m.name ILIKE ?)");
            String like = "%" + keyword.trim() + "%";
            args.add(like);
            args.add(like);
        }
        if (moveType != null && !moveType.isBlank()) {
            sql.append(" AND mv.move_type = ?");
            args.add(moveType);
        }
        appendDept(sql, args, deptIds);
        sql.append(" ORDER BY mv.occurred_at DESC, mv.id DESC LIMIT ?");
        args.add(safeLimit);

        return jdbc.query(sql.toString(), (rs, i) -> new MovementRow(
                rs.getLong("id"),
                rs.getObject("occurred_at", OffsetDateTime.class),
                rs.getString("material_code"),
                rs.getString("material_name"),
                rs.getString("warehouse_name"),
                rs.getString("move_type"),
                rs.getBigDecimal("qty"),
                rs.getBigDecimal("unit_cost"),
                rs.getBigDecimal("amount"),
                rs.getString("ref_type"),
                rs.getObject("ref_id") == null ? null : rs.getLong("ref_id")), args.toArray());
    }

    public StockSummary summary(List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return new StockSummary(0, 0, BigDecimal.ZERO, BigDecimal.ZERO, 0, List.of());
        }
        StringBuilder where = new StringBuilder(" WHERE b.qty_on_hand > 0");
        List<Object> args = new ArrayList<>();
        appendDept(where, args, deptIds);
        Object[] argArray = args.toArray();

        List<WarehouseSummary> warehouses = jdbc.query("""
                SELECT w.code, w.name, coalesce(sum(b.qty_on_hand), 0) AS qty,
                       coalesce(round(sum(b.qty_on_hand * b.unit_cost), 2), 0) AS amount
                FROM erp.st_batch b
                JOIN erp.md_warehouse w ON w.id = b.warehouse_id
                """ + where + " GROUP BY w.code, w.name ORDER BY amount DESC",
                (rs, i) -> new WarehouseSummary(
                        rs.getString("code"),
                        rs.getString("name"),
                        rs.getBigDecimal("qty"),
                        rs.getBigDecimal("amount")), argArray);

        BigDecimal totalQty = warehouses.stream().map(WarehouseSummary::qty)
                .reduce(BigDecimal.ZERO, BigDecimal::add);
        BigDecimal totalAmount = warehouses.stream().map(WarehouseSummary::amount)
                .reduce(BigDecimal.ZERO, BigDecimal::add);
        int batchCount = warehouses.isEmpty() ? 0 : jdbc.queryForObject(
                "SELECT count(*) FROM erp.st_batch b "
                        + "JOIN erp.md_warehouse w ON w.id = b.warehouse_id" + where,
                Integer.class, argArray);
        int materialCount = warehouses.isEmpty() ? 0 : jdbc.queryForObject(
                "SELECT count(DISTINCT b.material_id) FROM erp.st_batch b "
                        + "JOIN erp.md_warehouse w ON w.id = b.warehouse_id" + where,
                Integer.class, argArray);
        int slowMoving = warehouses.isEmpty() ? 0 : jdbc.queryForObject(
                "SELECT count(*) FROM erp.st_batch b "
                        + "JOIN erp.md_warehouse w ON w.id = b.warehouse_id" + where
                        + " AND (current_date - b.in_date) >= 180",
                Integer.class, argArray);
        return new StockSummary(batchCount, materialCount, totalQty, totalAmount,
                slowMoving, warehouses);
    }
}
```

- [ ] **Step 4: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-stock -am "-Dtest=StockQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS，3 个用例通过

---

## Task 7: 库存只读端点

**Files:**
- Create: `erp/erp-admin/src/main/java/com/erp/admin/biz/BizStockController.java`
- Test: `erp/erp-admin/src/test/java/com/erp/admin/biz/BizStockControllerTest.java`

- [ ] **Step 1: 写失败测试**

```java
package com.erp.admin.biz;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import com.erp.stock.query.StockQueryService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = BizStockController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class, BizScopeSupport.class, BizExceptionHandler.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class BizStockControllerTest {

    @Autowired private MockMvc mockMvc;
    @MockBean private JwtService jwtService;
    @MockBean private StockQueryService stockQueryService;
    @MockBean private DataScopeResolver dataScopeResolver;
    @MockBean private UserMapper userMapper;

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(get("/api/biz/stock/summary"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldReturnSummaryForAllScope() throws Exception {
        when(userMapper.findById(1L)).thenReturn(Map.of(
                "user_id", 1L, "user_name", "admin", "nick_name", "管理员", "dept_id", 1L));
        when(dataScopeResolver.resolve(eq(1L), eq("admin"), eq("管理员"), eq(1L)))
                .thenReturn(new LoginUser(1L, "admin", "管理员", 1L, null, "all"));
        when(stockQueryService.summary(isNull())).thenReturn(
                new StockQueryService.StockSummary(10, 4, BigDecimal.TEN,
                        new BigDecimal("1000"), 2, List.of()));

        mockMvc.perform(get("/api/biz/stock/summary")
                        .with(authentication(new UsernamePasswordAuthenticationToken(
                                1L, null, List.of()))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.batchCount").value(10))
                .andExpect(jsonPath("$.slowMovingCount").value(2));
    }
}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizStockControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 编译失败

- [ ] **Step 3: 实现 Controller**

```java
package com.erp.admin.biz;

import com.erp.admin.security.LoginUser;
import com.erp.stock.query.StockQueryService;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/biz/stock")
public class BizStockController {

    private final StockQueryService stockQueryService;
    private final BizScopeSupport scopeSupport;

    public BizStockController(StockQueryService stockQueryService, BizScopeSupport scopeSupport) {
        this.stockQueryService = stockQueryService;
        this.scopeSupport = scopeSupport;
    }

    @GetMapping("/batches")
    public Map<String, Object> batches(@RequestParam(value = "keyword", required = false) String keyword,
                                       @RequestParam(value = "warehouseCode", required = false) String warehouseCode,
                                       @RequestParam(value = "limit", defaultValue = "100") int limit,
                                       Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return Map.of("items", stockQueryService.batches(
                keyword, warehouseCode, limit, scopeSupport.scope(user)));
    }

    @GetMapping("/movements")
    public Map<String, Object> movements(@RequestParam(value = "keyword", required = false) String keyword,
                                         @RequestParam(value = "moveType", required = false) String moveType,
                                         @RequestParam(value = "limit", defaultValue = "100") int limit,
                                         Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return Map.of("items", stockQueryService.movements(
                keyword, moveType, limit, scopeSupport.scope(user)));
    }

    @GetMapping("/summary")
    public StockQueryService.StockSummary summary(Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return stockQueryService.summary(scopeSupport.scope(user));
    }
}
```

- [ ] **Step 4: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizStockControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS

---

## Task 8: 主数据查询服务

**Files:**
- Modify: `erp/erp-base/pom.xml`
- Create: `erp/erp-base/src/main/java/com/erp/base/master/MasterDataQueryService.java`
- Test: `erp/erp-base/src/test/java/com/erp/base/master/MasterDataQueryServiceTest.java`

- [ ] **Step 1: 补 erp-base 依赖**

把 `erp/erp-base/pom.xml` 的 `<dependencies>` 改为：

```xml
  <dependencies>
    <dependency>
      <groupId>com.erp</groupId>
      <artifactId>erp-common</artifactId>
      <version>1.0.0</version>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-jdbc</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-test</artifactId>
      <scope>test</scope>
    </dependency>
  </dependencies>
```

- [ ] **Step 2: 写失败测试**

```java
package com.erp.base.master;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class MasterDataQueryServiceTest {

    private JdbcTemplate jdbc;
    private MasterDataQueryService service;

    @BeforeEach
    void setUp() {
        jdbc = mock(JdbcTemplate.class);
        service = new MasterDataQueryService(jdbc);
    }

    @Test
    void shouldQueryOnlyActiveSuppliers() {
        when(jdbc.query(anyString(), any(org.springframework.jdbc.core.RowMapper.class)))
                .thenReturn(List.of(new MasterDataQueryService.Option(1L, "S001", "供应商A")));

        List<MasterDataQueryService.Option> rows = service.suppliers();

        assertThat(rows).hasSize(1);
        assertThat(rows.get(0).code()).isEqualTo("S001");
    }

    @Test
    void shouldBuildMaterialKeywordFilter() {
        MasterDataQueryService.Filter filter =
                MasterDataQueryService.materialFilter("螺丝");

        assertThat(filter.sql()).contains("AND (code ILIKE ? OR name ILIKE ?)");
        assertThat(filter.args()).containsExactly("%螺丝%", "%螺丝%");
    }
}
```

- [ ] **Step 3: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-base -am "-Dtest=MasterDataQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 编译失败

- [ ] **Step 4: 实现服务**

```java
package com.erp.base.master;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.List;

@Service
public class MasterDataQueryService {

    private final JdbcTemplate jdbc;

    public MasterDataQueryService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public record Option(long id, String code, String name) {
    }

    public record MaterialOption(long id, String code, String name, String spec, String unit) {
    }

    public record Filter(String sql, List<Object> args) {
    }

    public List<Option> suppliers() {
        return jdbc.query(
                "SELECT id, code, name FROM erp.md_supplier WHERE status = 'ACTIVE' ORDER BY code",
                (rs, i) -> new Option(rs.getLong("id"), rs.getString("code"),
                        rs.getString("name")));
    }

    public List<Option> warehouses() {
        return jdbc.query(
                "SELECT id, code, name FROM erp.md_warehouse WHERE status = 'ACTIVE' ORDER BY code",
                (rs, i) -> new Option(rs.getLong("id"), rs.getString("code"),
                        rs.getString("name")));
    }

    public List<MaterialOption> materials(String keyword) {
        Filter filter = materialFilter(keyword);
        return jdbc.query(
                "SELECT id, code, name, spec, unit FROM erp.md_material WHERE status = 'ACTIVE'"
                        + filter.sql() + " ORDER BY code LIMIT 50",
                (rs, i) -> new MaterialOption(rs.getLong("id"), rs.getString("code"),
                        rs.getString("name"), rs.getString("spec"), rs.getString("unit")),
                filter.args().toArray());
    }

    public static Filter materialFilter(String keyword) {
        StringBuilder sql = new StringBuilder();
        List<Object> args = new ArrayList<>();
        if (keyword != null && !keyword.isBlank()) {
            sql.append(" AND (code ILIKE ? OR name ILIKE ?)");
            String like = "%" + keyword.trim() + "%";
            args.add(like);
            args.add(like);
        }
        return new Filter(sql.toString(), args);
    }
}
```

- [ ] **Step 5: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-base -am "-Dtest=MasterDataQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS

---

## Task 9: 主数据与工作台端点

**Files:**
- Create: `erp/erp-admin/src/main/java/com/erp/admin/biz/BizMasterDataController.java`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/biz/BizWorkbenchService.java`
- Create: `erp/erp-admin/src/main/java/com/erp/admin/biz/BizWorkbenchController.java`

- [ ] **Step 1: 实现主数据 Controller**

```java
package com.erp.admin.biz;

import com.erp.base.master.MasterDataQueryService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/biz/master")
public class BizMasterDataController {

    private final MasterDataQueryService masterDataQueryService;

    public BizMasterDataController(MasterDataQueryService masterDataQueryService) {
        this.masterDataQueryService = masterDataQueryService;
    }

    @GetMapping("/suppliers")
    public Map<String, Object> suppliers() {
        return Map.of("items", masterDataQueryService.suppliers());
    }

    @GetMapping("/warehouses")
    public Map<String, Object> warehouses() {
        return Map.of("items", masterDataQueryService.warehouses());
    }

    @GetMapping("/materials")
    public Map<String, Object> materials(
            @RequestParam(value = "keyword", required = false) String keyword) {
        return Map.of("items", masterDataQueryService.materials(keyword));
    }
}
```

- [ ] **Step 2: 实现工作台聚合服务**

```java
package com.erp.admin.biz;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

@Service
public class BizWorkbenchService {

    private final JdbcTemplate jdbc;

    public BizWorkbenchService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public record Kpi(int pendingPoCount, int openPoCount, int draftGrnCount,
                      BigDecimal stockAmount, int pendingInvoiceCount,
                      int exceptionInvoiceCount) {
    }

    public record OverdueOrder(long id, String poNo, String supplierName, LocalDate expectedDate,
                               BigDecimal openQty, int overdueDays) {
    }

    public record RiskyInvoice(long id, String invoiceNo, String supplierName, String status,
                               BigDecimal amountTotal) {
    }

    public record Workbench(Kpi kpi, List<OverdueOrder> overdueOrders,
                            List<RiskyInvoice> riskyInvoices) {
    }

    /** 采购单与收货单的部门谓词；deptIds 为 null 表示全部数据。 */
    private static String deptClause(String column, List<Long> deptIds) {
        if (deptIds == null) return "";
        return " AND " + column + " IN ("
                + String.join(",", Collections.nCopies(deptIds.size(), "?")) + ")";
    }

    public Workbench load(List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return new Workbench(new Kpi(0, 0, 0, BigDecimal.ZERO, 0, 0),
                    List.of(), List.of());
        }
        Object[] args = deptIds == null ? new Object[0] : deptIds.toArray();

        int pendingPo = count("SELECT count(*) FROM erp.po_order o WHERE o.status = 'DRAFT'"
                + deptClause("o.dept_id", deptIds), args);
        int openPo = count("""
                SELECT count(*) FROM erp.po_order o
                WHERE o.status = 'APPROVED'
                  AND EXISTS (SELECT 1 FROM erp.po_line l
                               WHERE l.po_id = o.id AND l.qty > l.received_qty)
                """ + deptClause("o.dept_id", deptIds), args);
        int draftGrn = count("SELECT count(*) FROM erp.grn_receipt r WHERE r.status = 'DRAFT'"
                + deptClause("r.dept_id", deptIds), args);
        BigDecimal stockAmount = jdbc.queryForObject("""
                SELECT coalesce(round(sum(b.qty_on_hand * b.unit_cost), 2), 0)
                FROM erp.st_batch b
                JOIN erp.md_warehouse w ON w.id = b.warehouse_id
                WHERE b.qty_on_hand > 0
                """ + deptClause("w.dept_id", deptIds), BigDecimal.class, args);
        int pendingInvoice = count("""
                SELECT count(*) FROM erp.ap_invoice ai
                JOIN erp.po_order o ON o.id = ai.po_id
                WHERE ai.status IN ('VARIANCE', 'EXCEPTION') AND ai.approved_at IS NULL
                """ + deptClause("o.dept_id", deptIds), args);
        int exceptionInvoice = count("""
                SELECT count(*) FROM erp.ap_invoice ai
                JOIN erp.po_order o ON o.id = ai.po_id
                WHERE ai.status = 'EXCEPTION'
                """ + deptClause("o.dept_id", deptIds), args);

        List<Object> listArgs = new ArrayList<>();
        if (deptIds != null) listArgs.addAll(deptIds);
        listArgs.add(5);
        List<OverdueOrder> overdue = jdbc.query("""
                SELECT o.id, o.po_no, s.name AS supplier_name, o.expected_date,
                       coalesce((SELECT sum(l.qty - l.received_qty) FROM erp.po_line l
                                  WHERE l.po_id = o.id AND l.qty > l.received_qty), 0) AS open_qty,
                       (current_date - o.expected_date) AS overdue_days
                FROM erp.po_order o
                JOIN erp.md_supplier s ON s.id = o.supplier_id
                WHERE o.status = 'APPROVED' AND o.expected_date < current_date
                  AND EXISTS (SELECT 1 FROM erp.po_line l
                               WHERE l.po_id = o.id AND l.qty > l.received_qty)
                """ + deptClause("o.dept_id", deptIds)
                + " ORDER BY overdue_days DESC, o.id DESC LIMIT ?",
                (rs, i) -> new OverdueOrder(
                        rs.getLong("id"), rs.getString("po_no"), rs.getString("supplier_name"),
                        rs.getObject("expected_date", LocalDate.class),
                        rs.getBigDecimal("open_qty"), rs.getInt("overdue_days")),
                listArgs.toArray());

        List<Object> invoiceArgs = new ArrayList<>();
        if (deptIds != null) invoiceArgs.addAll(deptIds);
        invoiceArgs.add(5);
        List<RiskyInvoice> risky = jdbc.query("""
                SELECT ai.id, ai.invoice_no, s.name AS supplier_name, ai.status, ai.amount_total
                FROM erp.ap_invoice ai
                JOIN erp.po_order o ON o.id = ai.po_id
                JOIN erp.md_supplier s ON s.id = ai.supplier_id
                WHERE ai.status IN ('VARIANCE', 'EXCEPTION')
                """ + deptClause("o.dept_id", deptIds)
                + " ORDER BY ai.amount_total DESC, ai.id DESC LIMIT ?",
                (rs, i) -> new RiskyInvoice(
                        rs.getLong("id"), rs.getString("invoice_no"),
                        rs.getString("supplier_name"), rs.getString("status"),
                        rs.getBigDecimal("amount_total")),
                invoiceArgs.toArray());

        return new Workbench(new Kpi(pendingPo, openPo, draftGrn,
                stockAmount == null ? BigDecimal.ZERO : stockAmount,
                pendingInvoice, exceptionInvoice), overdue, risky);
    }

    private int count(String sql, Object[] args) {
        Integer value = jdbc.queryForObject(sql, Integer.class, args);
        return value == null ? 0 : value;
    }
}
```

- [ ] **Step 3: 实现工作台 Controller**

```java
package com.erp.admin.biz;

import com.erp.admin.security.LoginUser;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/biz/workbench")
public class BizWorkbenchController {

    private final BizWorkbenchService workbenchService;
    private final BizScopeSupport scopeSupport;

    public BizWorkbenchController(BizWorkbenchService workbenchService,
                                  BizScopeSupport scopeSupport) {
        this.workbenchService = workbenchService;
        this.scopeSupport = scopeSupport;
    }

    @GetMapping("")
    public BizWorkbenchService.Workbench load(Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return workbenchService.load(scopeSupport.scope(user));
    }
}
```

- [ ] **Step 4: 写工作台服务测试**

```java
package com.erp.admin.biz;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;

import java.math.BigDecimal;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class BizWorkbenchServiceTest {

    private JdbcTemplate jdbc;
    private BizWorkbenchService service;

    @BeforeEach
    void setUp() {
        jdbc = mock(JdbcTemplate.class);
        service = new BizWorkbenchService(jdbc);
    }

    @Test
    void shouldReturnZeroKpiWhenDeptScopeIsEmpty() {
        BizWorkbenchService.Workbench view = service.load(List.of());

        assertThat(view.kpi().pendingPoCount()).isZero();
        assertThat(view.kpi().stockAmount()).isEqualByComparingTo(BigDecimal.ZERO);
        assertThat(view.overdueOrders()).isEmpty();
    }

    @Test
    void shouldMapKpiFromDatabase() {
        when(jdbc.queryForObject(anyString(), any(Class.class), any(Object[].class)))
                .thenReturn(3, 2, 1, new BigDecimal("1234.56"), 4, 2);
        when(jdbc.query(anyString(), any(org.springframework.jdbc.core.RowMapper.class),
                any(Object[].class))).thenReturn(List.of());

        BizWorkbenchService.Workbench view = service.load(null);

        assertThat(view.kpi().pendingPoCount()).isEqualTo(3);
        assertThat(view.kpi().openPoCount()).isEqualTo(2);
        assertThat(view.kpi().draftGrnCount()).isEqualTo(1);
        assertThat(view.kpi().stockAmount()).isEqualByComparingTo(new BigDecimal("1234.56"));
        assertThat(view.kpi().pendingInvoiceCount()).isEqualTo(4);
        assertThat(view.kpi().exceptionInvoiceCount()).isEqualTo(2);
    }
}
```

- [ ] **Step 5: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizWorkbenchServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS

---

## Task 10: 采购单新建服务

**Files:**
- Modify: `erp/erp-trade/src/main/java/com/erp/trade/po/PoQueryService.java`
- Modify: `erp/erp-trade/src/test/java/com/erp/trade/po/PoQueryServiceTest.java`

- [ ] **Step 1: 追加失败测试**

在 `PoQueryServiceTest` 末尾追加：

```java
    @Test
    void shouldRejectEmptyLines() {
        PoQueryService.CreatePoRequest request = new PoQueryService.CreatePoRequest(
                1L, LocalDate.of(2024, 1, 1), null, List.of());

        assertThatThrownBy(() -> service.create(request, 7L, 2L))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessage("至少需要一行采购明细");
    }

    @Test
    void shouldRejectUnknownSupplier() {
        when(jdbc.queryForList(anyString(), eq(1L))).thenReturn(List.of());
        PoQueryService.CreatePoRequest request = new PoQueryService.CreatePoRequest(
                1L, LocalDate.of(2024, 1, 1), null,
                List.of(new PoQueryService.CreatePoLine(10L, BigDecimal.ONE, BigDecimal.TEN)));

        assertThatThrownBy(() -> service.create(request, 7L, 2L))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessage("供应商不存在或已停用");
    }

    @Test
    void shouldCreateDraftPoWithSequenceNumber() {
        when(jdbc.queryForList(anyString(), eq(1L))).thenReturn(List.of(Map.of(
                "code", "S001", "name", "供应商A")));
        when(jdbc.queryForList(anyString(), eq(10L))).thenReturn(List.of(Map.of(
                "code", "M001", "name", "物料A", "spec", "10*20", "unit", "件")));
        when(jdbc.queryForObject(anyString(), eq(Long.class))).thenReturn(42L);

        PoQueryService.CreatePoRequest request = new PoQueryService.CreatePoRequest(
                1L, LocalDate.of(2024, 1, 1), LocalDate.of(2024, 1, 20),
                List.of(new PoQueryService.CreatePoLine(10L,
                        new BigDecimal("100"), new BigDecimal("150"))));

        PoQueryService.PoDetail detail = service.create(request, 7L, 2L);

        assertThat(detail.head().poNo()).isEqualTo("PO-20240101-42");
        assertThat(detail.head().status()).isEqualTo("DRAFT");
        assertThat(detail.head().totalAmount()).isEqualByComparingTo(new BigDecimal("15000.00"));
        assertThat(detail.lines()).hasSize(1);
        assertThat(detail.lines().get(0).amount())
                .isEqualByComparingTo(new BigDecimal("15000.00"));
    }
```

- [ ] **Step 2: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-trade -am "-Dtest=PoQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 编译失败，找不到 `create` 方法

- [ ] **Step 3: 在 `PoQueryService` 追加实现**

```java
    @Transactional
    public PoDetail create(CreatePoRequest request, long userId, Long deptId) {
        if (request == null || request.lines() == null || request.lines().isEmpty()) {
            throw new IllegalArgumentException("至少需要一行采购明细");
        }
        if (request.orderDate() == null) {
            throw new IllegalArgumentException("下单日期不能为空");
        }
        if (request.supplierId() <= 0) {
            throw new IllegalArgumentException("请选择供应商");
        }

        List<Map<String, Object>> suppliers = jdbc.queryForList(
                "SELECT code, name FROM erp.md_supplier "
                        + "WHERE id = ? AND status = 'ACTIVE'", request.supplierId());
        if (suppliers.isEmpty()) {
            throw new IllegalArgumentException("供应商不存在或已停用");
        }
        String supplierCode = String.valueOf(suppliers.get(0).get("code"));
        String supplierName = String.valueOf(suppliers.get(0).get("name"));

        List<PoLineRow> computed = new ArrayList<>();
        BigDecimal total = BigDecimal.ZERO;
        for (int i = 0; i < request.lines().size(); i++) {
            CreatePoLine line = request.lines().get(i);
            int lineNo = i + 1;
            if (line == null || line.materialId() <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行未选择物料");
            }
            if (line.qty() == null || line.qty().compareTo(BigDecimal.ZERO) <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行数量必须大于 0");
            }
            if (line.unitPrice() == null || line.unitPrice().compareTo(BigDecimal.ZERO) < 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行单价不能为负");
            }
            List<Map<String, Object>> materials = jdbc.queryForList(
                    "SELECT code, name, spec, unit FROM erp.md_material "
                            + "WHERE id = ? AND status = 'ACTIVE'", line.materialId());
            if (materials.isEmpty()) {
                throw new IllegalArgumentException("第 " + lineNo + " 行物料不存在或已停用");
            }
            Map<String, Object> material = materials.get(0);
            BigDecimal amount = line.qty().multiply(line.unitPrice())
                    .setScale(2, RoundingMode.HALF_UP);
            total = total.add(amount);
            computed.add(new PoLineRow(0L, lineNo,
                    String.valueOf(material.get("code")),
                    String.valueOf(material.get("name")),
                    material.get("spec") == null ? null : String.valueOf(material.get("spec")),
                    String.valueOf(material.get("unit")),
                    line.qty(), BigDecimal.ZERO, line.qty(), line.unitPrice(), amount));
        }

        Long id = jdbc.queryForObject("SELECT nextval('erp.po_order_id_seq')", Long.class);
        long poId = id == null ? 0L : id;
        String poNo = "PO-" + request.orderDate().format(DAY) + "-" + poId;
        jdbc.update("""
                INSERT INTO erp.po_order
                  (id, po_no, supplier_id, order_date, expected_date, status, total_amount,
                   dept_id, created_by, created_by_agent)
                VALUES (?, ?, ?, ?, ?, 'DRAFT', ?, ?, ?, false)
                """, poId, poNo, request.supplierId(), request.orderDate(),
                request.expectedDate(), total, deptId, userId);

        for (PoLineRow row : computed) {
            jdbc.update("""
                    INSERT INTO erp.po_line
                      (po_id, line_no, material_id, qty, received_qty, unit_price, amount)
                    VALUES (?, ?, ?, ?, 0, ?, ?)
                    """, poId, row.lineNo(),
                    request.lines().get(row.lineNo() - 1).materialId(),
                    row.qty(), row.unitPrice(), row.amount());
        }

        PoRow head = new PoRow(poId, poNo, supplierCode, supplierName, request.orderDate(),
                request.expectedDate(), "DRAFT", computed.size(),
                computed.stream().map(PoLineRow::qty).reduce(BigDecimal.ZERO, BigDecimal::add),
                BigDecimal.ZERO, total, false);
        return new PoDetail(head, computed, List.of());
    }
```

> 需要在文件顶部补 `import org.springframework.transaction.annotation.Transactional;`（已有）与 `import java.math.RoundingMode;`（已有）。`DAY` 与 `RoundingMode` 在 Task 2 已导入。

- [ ] **Step 4: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-trade -am "-Dtest=PoQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS，7 个用例通过

---

## Task 11: 采购单新建端点

**Files:**
- Modify: `erp/erp-admin/src/main/java/com/erp/admin/biz/BizPurchaseController.java`
- Modify: `erp/erp-admin/src/test/java/com/erp/admin/biz/BizPurchaseControllerTest.java`

- [ ] **Step 1: 追加失败测试**

在 `BizPurchaseControllerTest` 追加：

```java
    @Test
    void shouldCreateDraftWithCurrentUserDept() throws Exception {
        loginAs("dept", List.of(2L));
        when(poQueryService.create(any(PoQueryService.CreatePoRequest.class), eq(7L), eq(2L)))
                .thenReturn(new PoQueryService.PoDetail(
                        new PoQueryService.PoRow(42L, "PO-20240101-42", "S001", "供应商A",
                                java.time.LocalDate.of(2024, 1, 1), null, "DRAFT", 1,
                                BigDecimal.TEN, BigDecimal.ZERO, new BigDecimal("1500"), false),
                        List.of(), List.of()));

        mockMvc.perform(post("/api/biz/purchase-orders")
                        .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                        .content("""
                                {"supplierId":1,"orderDate":"2024-01-01",
                                 "lines":[{"materialId":10,"qty":10,"unitPrice":150}]}
                                """)
                        .with(authentication(new org.springframework.security.authentication
                                .UsernamePasswordAuthenticationToken(7L, null, List.of()))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.head.poNo").value("PO-20240101-42"));
    }

    @Test
    void shouldMapValidationErrorTo422() throws Exception {
        loginAs("dept", List.of(2L));
        when(poQueryService.create(any(PoQueryService.CreatePoRequest.class), eq(7L), eq(2L)))
                .thenThrow(new IllegalArgumentException("至少需要一行采购明细"));

        mockMvc.perform(post("/api/biz/purchase-orders")
                        .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                        .content("{\"supplierId\":1,\"orderDate\":\"2024-01-01\",\"lines\":[]}")
                        .with(authentication(new org.springframework.security.authentication
                                .UsernamePasswordAuthenticationToken(7L, null, List.of()))))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.message").value("至少需要一行采购明细"));
    }
```

同时在 import 区补：

```java
import static org.mockito.ArgumentMatchers.any;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
```

- [ ] **Step 2: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizPurchaseControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 编译失败，找不到 `create` 方法与 `POST` 端点

- [ ] **Step 3: 追加 Controller 方法**

在 `BizPurchaseController` 中追加：

```java
    @PostMapping("")
    public PoQueryService.PoDetail create(
            @RequestBody PoQueryService.CreatePoRequest request,
            Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return poQueryService.create(request, user.userId(), user.deptId());
    }
```

并补 import：

```java
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
```

- [ ] **Step 4: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizPurchaseControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS，4 个用例通过

---

## Task 12: 从采购单生成收货单

**Files:**
- Modify: `erp/erp-trade/src/main/java/com/erp/trade/grn/GrnQueryService.java`
- Modify: `erp/erp-trade/src/test/java/com/erp/trade/grn/GrnQueryServiceTest.java`

- [ ] **Step 1: 追加失败测试**

```java
    @Test
    void shouldRejectUnknownPo() {
        when(jdbc.queryForList(contains("FROM erp.po_order"), any(Object[].class)))
                .thenReturn(List.of());
        GrnQueryService.CreateGrnRequest request = new GrnQueryService.CreateGrnRequest(
                java.time.LocalDate.of(2024, 1, 5), 1L, List.of());

        assertThatThrownBy(() -> service.createFromPo(9L, request, 7L, null))
                .isInstanceOf(java.util.NoSuchElementException.class)
                .hasMessage("采购单不存在");
    }

    @Test
    void shouldRejectQtyOverOpenQty() {
        when(jdbc.queryForList(contains("FROM erp.po_order"), any(Object[].class)))
                .thenReturn(List.of(Map.of("po_no", "PO-1", "status", "APPROVED", "dept_id", 2L)));
        when(jdbc.queryForList(contains("FROM erp.md_warehouse"), any(Object[].class)))
                .thenReturn(List.of(Map.of("id", 1L)));
        when(jdbc.queryForList(contains("FROM erp.po_line"), any(Object[].class)))
                .thenReturn(List.of(Map.of("id", 200L, "material_id", 10L,
                        "unit_price", new java.math.BigDecimal("150"),
                        "qty", new java.math.BigDecimal("100"),
                        "received_qty", new java.math.BigDecimal("40"))));

        GrnQueryService.CreateGrnRequest request = new GrnQueryService.CreateGrnRequest(
                java.time.LocalDate.of(2024, 1, 5), 1L,
                List.of(new GrnQueryService.CreateGrnLine(200L,
                        new java.math.BigDecimal("61"), null)));

        assertThatThrownBy(() -> service.createFromPo(9L, request, 7L, null))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("第 1 行数量超过可收数量（可收 60）");
    }
```

并在文件顶部确保有以下静态导入：

```java
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.Mockito.when;
import java.util.Map;
```

- [ ] **Step 2: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-trade -am "-Dtest=GrnQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 编译失败，找不到 `createFromPo`

- [ ] **Step 3: 追加实现**

在 `GrnQueryService` 中追加记录与事务方法：

```java
    public record CreateGrnLine(long poLineId, BigDecimal qty, String batchNo) {
    }

    public record CreateGrnRequest(LocalDate receiptDate, long warehouseId,
                                   List<CreateGrnLine> lines) {
    }

    @Transactional
    public GrnDetail createFromPo(long poId, CreateGrnRequest request, long userId,
                                  List<Long> deptIds) {
        if (request == null || request.receiptDate() == null) {
            throw new IllegalArgumentException("收货日期不能为空");
        }
        if (request.lines() == null || request.lines().isEmpty()) {
            throw new IllegalArgumentException("至少需要一行收货明细");
        }
        List<Map<String, Object>> heads = jdbc.queryForList(
                "SELECT po_no, status, dept_id FROM erp.po_order WHERE id = ?"
                        + (deptIds == null ? "" : " AND dept_id IN ("
                        + String.join(",", Collections.nCopies(deptIds.size(), "?")) + ")"),
                poId, deptIds == null ? new Object[0] : deptIds.toArray());
        if (heads.isEmpty()) {
            throw new NoSuchElementException("采购单不存在");
        }
        Map<String, Object> po = heads.get(0);
        if (!"APPROVED".equals(po.get("status"))) {
            throw new IllegalStateException("采购单未审批，不能生成收货单");
        }
        if (jdbc.queryForList("SELECT id FROM erp.md_warehouse "
                + "WHERE id = ? AND status = 'ACTIVE'", request.warehouseId()).isEmpty()) {
            throw new IllegalArgumentException("仓库不存在或已停用");
        }

        List<DraftLine> drafts = new ArrayList<>();
        for (int i = 0; i < request.lines().size(); i++) {
            CreateGrnLine line = request.lines().get(i);
            int lineNo = i + 1;
            if (line == null || line.poLineId() <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行未选择采购行");
            }
            List<Map<String, Object>> poLines = jdbc.queryForList(
                    "SELECT id, material_id, unit_price, qty, received_qty "
                            + "FROM erp.po_line WHERE id = ? AND po_id = ?",
                    line.poLineId(), poId);
            if (poLines.isEmpty()) {
                throw new IllegalArgumentException("第 " + lineNo + " 行不属于该采购单");
            }
            Map<String, Object> poLine = poLines.get(0);
            BigDecimal openQty = ((BigDecimal) poLine.get("qty"))
                    .subtract(poLine.get("received_qty") == null
                            ? BigDecimal.ZERO : (BigDecimal) poLine.get("received_qty"));
            if (line.qty() == null || line.qty().compareTo(BigDecimal.ZERO) <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行数量必须大于 0");
            }
            if (line.qty().compareTo(openQty) > 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行数量超过可收数量（可收 "
                        + openQty.stripTrailingZeros().toPlainString() + "）");
            }
            BigDecimal unitPrice = (BigDecimal) poLine.get("unit_price");
            drafts.add(new DraftLine(line.poLineId(),
                    ((Number) poLine.get("material_id")).longValue(),
                    line.qty(), line.batchNo(), unitPrice,
                    line.qty().multiply(unitPrice).setScale(2, RoundingMode.HALF_UP)));
        }

        Long sequence = jdbc.queryForObject("SELECT nextval('erp.grn_receipt_id_seq')", Long.class);
        long grnId = sequence == null ? 0L : sequence;
        String grnNo = "GRN-" + request.receiptDate().format(DAY) + "-" + grnId;
        jdbc.update("""
                INSERT INTO erp.grn_receipt
                  (id, grn_no, po_id, receipt_date, warehouse_id, status, dept_id,
                   created_by, created_by_agent)
                VALUES (?, ?, ?, ?, ?, 'DRAFT', ?, ?, false)
                """, grnId, grnNo, poId, request.receiptDate(), request.warehouseId(),
                po.get("dept_id"), userId);

        List<GrnLineRow> computed = new ArrayList<>();
        for (DraftLine draft : drafts) {
            String batchNo = draft.batchNo() == null || draft.batchNo().isBlank()
                    ? "B-" + grnNo + "-" + draft.poLineId() : draft.batchNo();
            jdbc.update("""
                    INSERT INTO erp.grn_line
                      (grn_id, po_line_id, material_id, qty, batch_no, unit_price)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """, grnId, draft.poLineId(), draft.materialId(), draft.qty(),
                    batchNo, draft.unitPrice());
            computed.add(new GrnLineRow(0L, draft.poLineId(), null, null, null,
                    draft.qty(), batchNo, draft.unitPrice(), draft.amount()));
        }
        // 收货数量只在过账时累加，这里不更新 po_line.received_qty。
        GrnRow head = new GrnRow(grnId, grnNo, String.valueOf(po.get("po_no")), null,
                request.receiptDate(), null, "DRAFT", BigDecimal.ZERO, BigDecimal.ZERO, false);
        return new GrnDetail(head, computed);
    }

    private record DraftLine(long poLineId, long materialId, BigDecimal qty, String batchNo,
                             BigDecimal unitPrice, BigDecimal amount) {
    }
```

> 上面这段依赖 `DAY`、`RoundingMode`、`Transactional`，需补 import：
>
> ```java
> import org.springframework.transaction.annotation.Transactional;
> import java.math.RoundingMode;
> import java.time.format.DateTimeFormatter;
> ```
>
> 并在类中加常量：
>
> ```java
> private static final DateTimeFormatter DAY = DateTimeFormatter.BASIC_ISO_DATE;
> ```

- [ ] **Step 4: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-trade -am "-Dtest=GrnQueryServiceTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS，5 个用例通过

---

## Task 13: 生成收货单端点

**Files:**
- Modify: `erp/erp-admin/src/main/java/com/erp/admin/biz/BizPurchaseController.java`
- Modify: `erp/erp-admin/src/test/java/com/erp/admin/biz/BizPurchaseControllerTest.java`

- [ ] **Step 1: 追加失败测试**

```java
    @Test
    void shouldCreateReceiptDraftFromPo() throws Exception {
        loginAs("dept", List.of(2L));
        when(grnQueryService.createFromPo(eq(9L), any(GrnQueryService.CreateGrnRequest.class),
                eq(7L), eq(List.of(2L))))
                .thenReturn(new GrnQueryService.GrnDetail(
                        new GrnQueryService.GrnRow(42L, "GRN-20240105-42", "PO-1", "供应商A",
                                LocalDate.of(2024, 1, 5), "主仓", "DRAFT",
                                java.math.BigDecimal.ZERO, java.math.BigDecimal.ZERO, false),
                        List.of()));

        mockMvc.perform(post("/api/biz/purchase-orders/9/receipts")
                        .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                        .content("""
                                {"receiptDate":"2024-01-05","warehouseId":1,
                                 "lines":[{"poLineId":10,"qty":40,"batchNo":""}]}
                                """)
                        .with(authentication(new org.springframework.security.authentication
                                .UsernamePasswordAuthenticationToken(7L, null, List.of()))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.head.grnNo").value("GRN-20240105-42"));
    }
```

- [ ] **Step 2: 运行测试确认失败**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizPurchaseControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: 404 或编译失败（端点不存在）

- [ ] **Step 3: 追加端点**

> 注意：Task 3 为了让代码在当时可编译，`BizPurchaseController` 暂时没有 `GrnQueryService`。本步需要先把它加回来：
>
> 1. 补 import：`import com.erp.trade.grn.GrnQueryService;`、`import java.util.List;`
> 2. 加字段 `private final GrnQueryService grnQueryService;`
> 3. 构造函数参数加入 `GrnQueryService grnQueryService` 并赋值
> 4. 测试类补 `@MockBean private GrnQueryService grnQueryService;` 与对应 import

在 `BizPurchaseController` 中追加：

```java
    @PostMapping("/{id}/receipts")
    public GrnQueryService.GrnDetail createReceipt(
            @PathVariable("id") long id,
            @RequestBody GrnQueryService.CreateGrnRequest request,
            Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        List<Long> scope = scopeSupport.scope(user);
        return grnQueryService.createFromPo(id, request, user.userId(), scope);
    }
```

并补 import：`import java.util.List;`

- [ ] **Step 4: 运行测试确认通过**

Run: `mvn -f erp/pom.xml -q -pl erp-admin -am "-Dtest=BizPurchaseControllerTest" "-Dsurefire.failIfNoSpecifiedTests=false" test`
Expected: BUILD SUCCESS，5 个用例通过

- [ ] **Step 5: 跑全部 Java 测试**

Run: `mvn -f erp/pom.xml -q test`
Expected: BUILD SUCCESS，原有用例 + 新增用例全部通过

---

## Task 14: 前端接口与共享状态

**Files:**
- Modify: `desktop/src/api.js`
- Create: `desktop/src/workbenchState.js`

- [ ] **Step 1: 在 `api.js` 末尾追加接口函数**

```js
function queryString(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, value);
    }
  });
  const text = search.toString();
  return text ? `?${text}` : '';
}

export async function getWorkbench(token) {
  return requestJson('/api/biz/workbench', { token });
}

export async function postPoApprove(token, id) {
  return requestJson(`/api/po/${id}/approve`, { method: 'POST', token });
}

export async function listPurchaseOrders(token, params = {}) {
  return requestJson(`/api/biz/purchase-orders${queryString(params)}`, { token });
}

export async function getPurchaseOrder(token, id) {
  return requestJson(`/api/biz/purchase-orders/${id}`, { token });
}

export async function createPurchaseOrder(token, payload) {
  return requestJson('/api/biz/purchase-orders', { method: 'POST', token, body: payload });
}

export async function createReceiptFromPo(token, poId, payload) {
  return requestJson(`/api/biz/purchase-orders/${poId}/receipts`, {
    method: 'POST', token, body: payload
  });
}

export async function listReceipts(token, params = {}) {
  return requestJson(`/api/biz/receipts${queryString(params)}`, { token });
}

export async function getReceipt(token, id) {
  return requestJson(`/api/biz/receipts/${id}`, { token });
}

export async function listStockBatches(token, params = {}) {
  return requestJson(`/api/biz/stock/batches${queryString(params)}`, { token });
}

export async function listStockMovements(token, params = {}) {
  return requestJson(`/api/biz/stock/movements${queryString(params)}`, { token });
}

export async function getStockSummary(token) {
  return requestJson('/api/biz/stock/summary', { token });
}

export async function listMasterSuppliers(token) {
  return requestJson('/api/biz/master/suppliers', { token });
}

export async function listMasterWarehouses(token) {
  return requestJson('/api/biz/master/warehouses', { token });
}

export async function listMasterMaterials(token, keyword) {
  return requestJson(`/api/biz/master/materials${queryString({ keyword })}`, { token });
}
```

- [ ] **Step 2: 创建 `workbenchState.js`**

```js
import { reactive } from 'vue';

/** 业务主体页签与焦点：由工作台/详情按钮驱动，App.vue 只读。 */
export const bizNav = reactive({
  tab: 'workbench',
  orderFocusId: null,
  orderFocusTick: 0,
  orderCreateTick: 0,
  invoiceFocusId: null,
  invoiceFocusTick: 0
});

export function goTab(tab) {
  bizNav.tab = tab;
}

export function openOrder(id) {
  bizNav.tab = 'purchase';
  bizNav.orderFocusId = id;
  bizNav.orderFocusTick += 1;
}

export function newOrder() {
  bizNav.tab = 'purchase';
  bizNav.orderCreateTick += 1;
}

export function openInvoice(id) {
  bizNav.tab = 'ap';
  bizNav.invoiceFocusId = id;
  bizNav.invoiceFocusTick += 1;
}

/** 右侧 Agent 停靠栏：三态 + 当前页签 + 待预填目标。 */
export const agentDock = reactive({
  mode: 'normal',
  tab: 'chat',
  pendingTarget: ''
});

export function askAgent(targetRef) {
  if (agentDock.mode === 'collapsed') agentDock.mode = 'normal';
  agentDock.tab = 'track';
  agentDock.pendingTarget = String(targetRef || '');
}

export function toggleDock(mode) {
  agentDock.mode = agentDock.mode === mode ? 'normal' : mode;
}
```

- [ ] **Step 3: 构建验证**

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`，无报错（此时新函数尚未被引用，允许）

---

## Task 15: 共享样式

**Files:**
- Modify: `desktop/src/styles/theme.css`（在文件末尾追加）

- [ ] **Step 1: 追加业务区与停靠栏样式**

```css
/* --------------------------------------------------------------------------
   Business workspace + Agent dock
   -------------------------------------------------------------------------- */

.biz-page {
  height: 100%;
  overflow: auto;
  padding: 22px 26px 40px;
}

.biz-page > * + * {
  margin-top: 14px;
}

.biz-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.biz-toolbar .spacer {
  margin-left: auto;
}

.biz-kpi-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(158px, 1fr));
  gap: 10px;
}

.biz-split {
  display: flex;
  height: 100%;
  min-height: 0;
  min-width: 0;
}

.biz-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: transparent;
}

.agent-dock {
  position: relative;
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-left: 1px solid var(--line-strong);
  background: var(--surface);
  transition: width 220ms cubic-bezier(0.22, 1, 0.36, 1);
}

.agent-dock::before {
  content: "";
  position: absolute;
  inset: 0 0 auto;
  height: 3px;
  background: var(--accent);
  opacity: 0.7;
}

.agent-dock.is-collapsed {
  width: 56px;
  flex: 0 0 56px;
}

.agent-dock.is-normal {
  width: 400px;
  flex: 0 0 400px;
}

.agent-dock.is-wide {
  width: 60%;
  max-width: 760px;
  flex: 0 0 60%;
}

.agent-dock-head {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 14px 12px 10px;
  border-bottom: 1px solid var(--line);
}

.agent-dock-tabs {
  display: flex;
  gap: 4px;
  min-width: 0;
  overflow: hidden;
}

.agent-dock-tab {
  padding: 6px 10px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: transparent;
  color: var(--muted);
  font-family: var(--font-body);
  font-size: 12.5px;
  white-space: nowrap;
  cursor: pointer;
}

.agent-dock-tab.active {
  border-color: rgba(177, 90, 42, 0.34);
  background: var(--accent-soft);
  color: var(--accent-deep);
  font-weight: 500;
}

.agent-dock-actions {
  display: flex;
  gap: 4px;
  margin-left: auto;
}

.agent-dock-icon {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: rgba(255, 253, 248, 0.7);
  color: var(--text-soft);
  font-family: var(--font-mono);
  font-size: 11px;
  cursor: pointer;
}

.agent-dock-icon:hover {
  border-color: var(--accent);
  color: var(--accent-deep);
}

.agent-dock-body {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.agent-dock-body > * {
  height: 100%;
  min-height: 0;
}

.agent-dock-empty {
  padding: 18px 12px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.workspace-dialog .el-dialog__body {
  max-height: 76vh;
  overflow: auto;
  padding-top: 4px;
}
```

- [ ] **Step 2: 构建验证**

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`，无报错

---

## Task 16: 工作台视图

**Files:**
- Create: `desktop/src/views/WorkbenchView.vue`

- [ ] **Step 1: 实现视图**

```vue
<template>
  <div class="biz-page">
    <section class="panel">
      <div class="panel-head">
        <div>
          <p class="kicker">Today</p>
          <h3 class="panel-title">业务概览</h3>
          <p class="panel-sub">采购、收货、库存与应付的当期状态；数据范围随登录权限收窄。</p>
        </div>
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      </div>

      <div class="biz-kpi-row">
        <div class="metric">
          <span class="metric-label">待审批采购单</span>
          <strong class="metric-value">{{ kpi.pendingPoCount }}</strong>
          <span class="metric-note">DRAFT 状态</span>
        </div>
        <div class="metric">
          <span class="metric-label">未收齐订单</span>
          <strong class="metric-value">{{ kpi.openPoCount }}</strong>
          <span class="metric-note">APPROVED 且存在未收行</span>
        </div>
        <div class="metric">
          <span class="metric-label">库存总额</span>
          <strong class="metric-value">{{ money(kpi.stockAmount) }}</strong>
          <span class="metric-note">在库批次成本</span>
        </div>
        <div class="metric">
          <span class="metric-label">草稿收货单</span>
          <strong class="metric-value">{{ kpi.draftGrnCount }}</strong>
          <span class="metric-note">待过账</span>
        </div>
        <div class="metric">
          <span class="metric-label">待放行发票</span>
          <strong class="metric-value">{{ kpi.pendingInvoiceCount }}</strong>
          <span class="metric-note">价差或存在阻断</span>
        </div>
        <div class="metric danger">
          <span class="metric-label">异常发票</span>
          <strong class="metric-value">{{ kpi.exceptionInvoiceCount }}</strong>
          <span class="metric-note">需填写理由放行</span>
        </div>
      </div>

      <p v-if="error" class="error-text">{{ error }}</p>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h3 class="panel-title">逾期未收齐订单</h3>
          <p class="panel-sub">交期已过但仍存在未收数量，按逾期天数排序。</p>
        </div>
      </div>
      <el-table :data="overdueOrders" size="small" border
                @row-click="(row) => openOrder(row.id)">
        <el-table-column prop="poNo" label="采购单号" width="190" />
        <el-table-column prop="supplierName" label="供应商" min-width="140" />
        <el-table-column prop="expectedDate" label="交期" width="110" />
        <el-table-column label="未收数量" width="110" align="right">
          <template #default="{ row }">{{ num(row.openQty) }}</template>
        </el-table-column>
        <el-table-column label="逾期天数" width="100" align="right">
          <template #default="{ row }">{{ row.overdueDays }}</template>
        </el-table-column>
      </el-table>
      <div v-if="!loading && !overdueOrders.length" class="empty-state">没有逾期订单</div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h3 class="panel-title">异常与价差发票</h3>
          <p class="panel-sub">点击行进入应付发票并打开详情。</p>
        </div>
      </div>
      <el-table :data="riskyInvoices" size="small" border
                @row-click="(row) => openInvoice(row.id)">
        <el-table-column prop="invoiceNo" label="发票号" width="220" />
        <el-table-column prop="supplierName" label="供应商" min-width="140" />
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="row.status === 'EXCEPTION' ? 'danger' : 'warning'" size="small">
              {{ row.status === 'EXCEPTION' ? '存在阻断' : '有价差' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="价税合计" width="130" align="right">
          <template #default="{ row }">{{ money(row.amountTotal) }}</template>
        </el-table-column>
      </el-table>
      <div v-if="!loading && !riskyInvoices.length" class="empty-state">没有异常发票</div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h3 class="panel-title">快捷入口</h3>
          <p class="panel-sub">新建单据，或把重交互的 Agent 场景放在全屏弹层里处理。</p>
        </div>
      </div>
      <div class="chip-row">
        <button type="button" class="chip" @click="newOrder">新建采购单</button>
        <button type="button" class="chip" @click="emit('open-overlay', 'entry')">单据录入</button>
        <button type="button" class="chip" @click="emit('open-overlay', 'supplier-risk')">
          供应商风险
        </button>
      </div>
    </section>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue';
import { getWorkbench } from '../api';
import { newOrder as startNewOrder, openInvoice, openOrder } from '../workbenchState';

const props = defineProps({ session: { type: Object, required: true } });
const emit = defineEmits(['open-overlay']);

const loading = ref(false);
const error = ref('');
const kpi = reactive({
  pendingPoCount: 0,
  openPoCount: 0,
  draftGrnCount: 0,
  stockAmount: 0,
  pendingInvoiceCount: 0,
  exceptionInvoiceCount: 0
});
const overdueOrders = ref([]);
const riskyInvoices = ref([]);

function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

function newOrder() {
  startNewOrder();
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const data = await getWorkbench(props.session.token);
    Object.assign(kpi, data.kpi || {});
    overdueOrders.value = data.overdueOrders || [];
    riskyInvoices.value = data.riskyInvoices || [];
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>
```

- [ ] **Step 2: 构建验证**

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`

---

## Task 17: 采购订单视图与新建弹窗

**Files:**
- Create: `desktop/src/components/CreatePurchaseOrderDialog.vue`
- Create: `desktop/src/views/PurchaseOrderView.vue`

- [ ] **Step 1: 实现新建采购单弹窗**

```vue
<template>
  <el-dialog :model-value="modelValue" title="新建采购单" width="880px"
             @update:model-value="emit('update:modelValue', $event)">
    <div class="form-grid">
      <el-select v-model="form.supplierId" filterable placeholder="供应商" style="width: 100%">
        <el-option v-for="item in suppliers" :key="item.id"
                   :label="`${item.code} · ${item.name}`" :value="item.id" />
      </el-select>
      <el-date-picker v-model="form.orderDate" type="date" value-format="YYYY-MM-DD"
                      placeholder="下单日期" style="width: 100%" />
      <el-date-picker v-model="form.expectedDate" type="date" value-format="YYYY-MM-DD"
                      placeholder="交期（可空）" style="width: 100%" />
    </div>

    <el-table :data="form.lines" size="small" border class="line-table">
      <el-table-column label="#" width="46">
        <template #default="{ $index }">{{ $index + 1 }}</template>
      </el-table-column>
      <el-table-column label="物料" min-width="220">
        <template #default="{ row }">
          <el-select v-model="row.materialId" filterable placeholder="选择物料"
                     style="width: 100%">
            <el-option v-for="item in materials" :key="item.id"
                       :label="`${item.code} · ${item.name}`" :value="item.id" />
          </el-select>
        </template>
      </el-table-column>
      <el-table-column label="数量" width="140">
        <template #default="{ row }">
          <el-input-number v-model="row.qty" :min="0" :step="1" controls-position="right"
                           style="width: 100%" />
        </template>
      </el-table-column>
      <el-table-column label="单价" width="140">
        <template #default="{ row }">
          <el-input-number v-model="row.unitPrice" :min="0" :step="1" controls-position="right"
                           style="width: 100%" />
        </template>
      </el-table-column>
      <el-table-column label="金额" width="120" align="right">
        <template #default="{ row }">{{ money(lineAmount(row)) }}</template>
      </el-table-column>
      <el-table-column width="60">
        <template #default="{ $index }">
          <el-button link type="danger" @click="removeLine($index)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="line-foot">
      <el-button size="small" @click="addLine">添加一行</el-button>
      <span class="muted">合计：{{ money(total) }}</span>
    </div>

    <p v-if="error" class="error-text">{{ error }}</p>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">创建草稿</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import {
  createPurchaseOrder, listMasterMaterials, listMasterSuppliers
} from '../api';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  session: { type: Object, required: true }
});
const emit = defineEmits(['update:modelValue', 'created']);

const suppliers = ref([]);
const materials = ref([]);
const submitting = ref(false);
const error = ref('');
const form = reactive({
  supplierId: null,
  orderDate: '',
  expectedDate: '',
  lines: []
});

const total = computed(() => form.lines.reduce((sum, row) => sum + lineAmount(row), 0));

function lineAmount(row) {
  return Number(row.qty || 0) * Number(row.unitPrice || 0);
}

function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

function reset() {
  form.supplierId = null;
  form.orderDate = '';
  form.expectedDate = '';
  form.lines = [{ materialId: null, qty: 1, unitPrice: 0 }];
  error.value = '';
}

function addLine() {
  form.lines.push({ materialId: null, qty: 1, unitPrice: 0 });
}

function removeLine(index) {
  form.lines.splice(index, 1);
  if (!form.lines.length) addLine();
}

async function loadOptions() {
  try {
    const [supplierData, materialData] = await Promise.all([
      listMasterSuppliers(props.session.token),
      listMasterMaterials(props.session.token)
    ]);
    suppliers.value = supplierData.items || [];
    materials.value = materialData.items || [];
  } catch (e) {
    error.value = e.message;
  }
}

async function submit() {
  submitting.value = true;
  error.value = '';
  try {
    await createPurchaseOrder(props.session.token, {
      supplierId: form.supplierId,
      orderDate: form.orderDate,
      expectedDate: form.expectedDate || null,
      lines: form.lines.map((row) => ({
        materialId: row.materialId,
        qty: row.qty,
        unitPrice: row.unitPrice
      }))
    });
    ElMessage.success('采购单草稿已创建');
    emit('update:modelValue', false);
    emit('created');
  } catch (e) {
    error.value = e.message;
  } finally {
    submitting.value = false;
  }
}

watch(() => props.modelValue, (open) => {
  if (open) {
    reset();
    loadOptions();
  }
});
</script>

<style scoped>
.form-grid {
  display: grid;
  grid-template-columns: 1.4fr 1fr 1fr;
  gap: 10px;
  margin-bottom: 14px;
}

.line-table :deep(.el-table__cell) {
  padding: 6px 0;
}

.line-foot {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 12px;
}
</style>
```

- [ ] **Step 2: 实现采购订单视图**

```vue
<template>
  <div class="biz-page">
    <section class="panel">
      <div class="panel-head">
        <div>
          <p class="kicker">Purchase order</p>
          <h3 class="panel-title">采购订单</h3>
          <p class="panel-sub">人工新建的单据从草稿开始，审批后才允许生成收货单。</p>
        </div>
        <div class="biz-toolbar">
          <el-select v-model="status" size="small" style="width: 140px" @change="load">
            <el-option label="全部状态" value="" />
            <el-option label="草稿" value="DRAFT" />
            <el-option label="已审批" value="APPROVED" />
            <el-option label="已关闭" value="CLOSED" />
          </el-select>
          <el-input v-model="keyword" size="small" style="width: 200px"
                    placeholder="单号或供应商" clearable @keyup.enter="load" />
          <el-button size="small" :loading="loading" @click="load">刷新</el-button>
          <el-button type="primary" size="small" @click="createVisible = true">新建采购单</el-button>
        </div>
      </div>

      <p v-if="error" class="error-text">{{ error }}</p>

      <el-table v-loading="loading" :data="orders" size="small" border highlight-current-row
                @row-click="(row) => openDetail(row.id)">
        <el-table-column prop="poNo" label="采购单号" width="200" show-overflow-tooltip />
        <el-table-column prop="supplierName" label="供应商" min-width="150" />
        <el-table-column prop="orderDate" label="下单日期" width="110" />
        <el-table-column prop="expectedDate" label="交期" width="110" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="收货进度" width="130" align="right">
          <template #default="{ row }">{{ num(row.receivedQty) }} / {{ num(row.totalQty) }}</template>
        </el-table-column>
        <el-table-column label="金额" width="130" align="right">
          <template #default="{ row }">{{ money(row.totalAmount) }}</template>
        </el-table-column>
        <el-table-column label="来源" width="90">
          <template #default="{ row }">
            <span class="muted">{{ row.createdByAgent ? 'Agent' : '人工' }}</span>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="!loading && !orders.length" class="empty-state">没有采购订单</div>
    </section>

    <el-drawer v-model="detailVisible" size="620px" :title="detail?.head?.poNo || '采购单详情'">
      <div v-if="detail" class="detail-body">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="供应商">{{ detail.head.supplierName }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            {{ statusLabel(detail.head.status) }}
          </el-descriptions-item>
          <el-descriptions-item label="下单日期">{{ detail.head.orderDate }}</el-descriptions-item>
          <el-descriptions-item label="交期">{{ detail.head.expectedDate || '—' }}</el-descriptions-item>
          <el-descriptions-item label="总数量">{{ num(detail.head.totalQty) }}</el-descriptions-item>
          <el-descriptions-item label="已收数量">{{ num(detail.head.receivedQty) }}</el-descriptions-item>
          <el-descriptions-item label="金额" :span="2">
            {{ money(detail.head.totalAmount) }}
          </el-descriptions-item>
        </el-descriptions>

        <div class="biz-toolbar">
          <el-button v-if="detail.head.status === 'DRAFT'" type="primary" size="small"
                     :loading="approving" @click="approve">审批</el-button>
          <el-button v-if="detail.head.status === 'APPROVED'" size="small"
                     @click="receiptVisible = true">生成收货单</el-button>
          <el-button size="small" @click="askAgent(detail.head.poNo)">问 Agent</el-button>
        </div>

        <h4>采购明细</h4>
        <el-table :data="detail.lines" size="small" border>
          <el-table-column prop="lineNo" label="#" width="46" />
          <el-table-column prop="materialCode" label="物料编码" width="110" />
          <el-table-column prop="materialName" label="物料名称" min-width="150" />
          <el-table-column label="数量" width="90" align="right">
            <template #default="{ row }">{{ num(row.qty) }}</template>
          </el-table-column>
          <el-table-column label="已收" width="90" align="right">
            <template #default="{ row }">{{ num(row.receivedQty) }}</template>
          </el-table-column>
          <el-table-column label="未收" width="90" align="right">
            <template #default="{ row }">{{ num(row.openQty) }}</template>
          </el-table-column>
          <el-table-column label="单价" width="100" align="right">
            <template #default="{ row }">{{ num(row.unitPrice) }}</template>
          </el-table-column>
          <el-table-column label="金额" width="110" align="right">
            <template #default="{ row }">{{ money(row.amount) }}</template>
          </el-table-column>
        </el-table>

        <h4>关联收货单</h4>
        <el-table :data="detail.receipts" size="small" border>
          <el-table-column prop="grnNo" label="收货单号" width="200" />
          <el-table-column prop="receiptDate" label="收货日期" width="110" />
          <el-table-column prop="warehouseName" label="仓库" min-width="120" />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">{{ row.status === 'POSTED' ? '已过账' : '草稿' }}</template>
          </el-table-column>
          <el-table-column label="数量" width="100" align="right">
            <template #default="{ row }">{{ num(row.receivedQty) }}</template>
          </el-table-column>
        </el-table>
        <div v-if="!detail.receipts.length" class="empty-state">还没有关联收货单</div>
      </div>
    </el-drawer>

    <CreatePurchaseOrderDialog v-model="createVisible" :session="session" @created="load" />
    <CreateReceiptDialog v-model="receiptVisible" :session="session" :po-detail="detail"
                         @created="onReceiptCreated" />
  </div>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import {
  getPurchaseOrder, listPurchaseOrders, postPoApprove
} from '../api';
import { askAgent, bizNav } from '../workbenchState';
import CreatePurchaseOrderDialog from '../components/CreatePurchaseOrderDialog.vue';
import CreateReceiptDialog from '../components/CreateReceiptDialog.vue';

const props = defineProps({ session: { type: Object, required: true } });

const orders = ref([]);
const loading = ref(false);
const error = ref('');
const status = ref('');
const keyword = ref('');

const detailVisible = ref(false);
const detail = ref(null);
const approving = ref(false);
const createVisible = ref(false);
const receiptVisible = ref(false);

function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

function statusLabel(value) {
  if (value === 'DRAFT') return '草稿';
  if (value === 'APPROVED') return '已审批';
  if (value === 'CLOSED') return '已关闭';
  return value || '—';
}

function statusTag(value) {
  if (value === 'DRAFT') return 'info';
  if (value === 'APPROVED') return 'success';
  return '';
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const data = await listPurchaseOrders(props.session.token, {
      status: status.value,
      keyword: keyword.value,
      limit: 100
    });
    orders.value = data.items || [];
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

async function openDetail(id) {
  try {
    detail.value = await getPurchaseOrder(props.session.token, id);
    detailVisible.value = true;
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function approve() {
  approving.value = true;
  try {
    await postPoApprove(props.session.token, detail.value.head.id);
    ElMessage.success('已审批');
    await openDetail(detail.value.head.id);
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    approving.value = false;
  }
}

function onReceiptCreated() {
  if (detail.value) openDetail(detail.value.head.id);
  load();
}

watch(() => bizNav.orderFocusTick, () => {
  if (bizNav.orderFocusId) openDetail(bizNav.orderFocusId);
});

watch(() => bizNav.orderCreateTick, () => {
  createVisible.value = true;
});

onMounted(load);
</script>

<style scoped>
.detail-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.detail-body h4 {
  margin: 4px 0 0;
  font-size: 15px;
}
</style>
```

> `postPoApprove` 已在 Task 14 加入 `api.js`；审批接口返回 204，`requestJson` 会返回 `null`，行为正确。

- [ ] **Step 3: 构建验证**

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`（`CreateReceiptDialog` 在下一任务创建；若先构建会报缺失，按 Task 18 完成后再构建）

---

## Task 18: 生成的收货单弹窗与收货管理视图

**Files:**
- Create: `desktop/src/components/CreateReceiptDialog.vue`
- Create: `desktop/src/views/ReceiptView.vue`

- [ ] **Step 1: 实现生成收货单弹窗**

```vue
<template>
  <el-dialog :model-value="modelValue" title="生成收货单草稿" width="760px"
             @update:model-value="emit('update:modelValue', $event)">
    <div class="form-grid">
      <el-date-picker v-model="form.receiptDate" type="date" value-format="YYYY-MM-DD"
                      placeholder="收货日期" style="width: 100%" />
      <el-select v-model="form.warehouseId" placeholder="收货仓库" style="width: 100%">
        <el-option v-for="item in warehouses" :key="item.id"
                   :label="`${item.code} · ${item.name}`" :value="item.id" />
      </el-select>
    </div>

    <el-table :data="form.lines" size="small" border>
      <el-table-column prop="materialName" label="物料" min-width="160" />
      <el-table-column label="可收数量" width="110" align="right">
        <template #default="{ row }">{{ num(row.openQty) }}</template>
      </el-table-column>
      <el-table-column label="本次收货" width="150">
        <template #default="{ row }">
          <el-input-number v-model="row.qty" :min="0" :max="row.openQty" :step="1"
                           controls-position="right" style="width: 100%" />
        </template>
      </el-table-column>
      <el-table-column label="批次号" width="180">
        <template #default="{ row }">
          <el-input v-model="row.batchNo" placeholder="留空自动生成" />
        </template>
      </el-table-column>
    </el-table>

    <p v-if="error" class="error-text">{{ error }}</p>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">生成草稿</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { createReceiptFromPo, listMasterWarehouses } from '../api';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  session: { type: Object, required: true },
  poDetail: { type: Object, default: null }
});
const emit = defineEmits(['update:modelValue', 'created']);

const warehouses = ref([]);
const submitting = ref(false);
const error = ref('');
const form = reactive({
  receiptDate: '',
  warehouseId: null,
  lines: []
});

function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

function reset() {
  error.value = '';
  form.receiptDate = new Date().toISOString().slice(0, 10);
  form.warehouseId = null;
  form.lines = (props.poDetail?.lines || [])
    .filter((line) => Number(line.openQty) > 0)
    .map((line) => ({
      poLineId: line.id,
      materialName: line.materialName,
      openQty: Number(line.openQty),
      qty: Number(line.openQty),
      batchNo: ''
    }));
}

async function loadWarehouses() {
  try {
    const data = await listMasterWarehouses(props.session.token);
    warehouses.value = data.items || [];
  } catch (e) {
    error.value = e.message;
  }
}

async function submit() {
  submitting.value = true;
  error.value = '';
  try {
    await createReceiptFromPo(props.session.token, props.poDetail.head.id, {
      receiptDate: form.receiptDate,
      warehouseId: form.warehouseId,
      lines: form.lines.map((row) => ({
        poLineId: row.poLineId,
        qty: row.qty,
        batchNo: row.batchNo
      }))
    });
    ElMessage.success('收货单草稿已生成');
    emit('update:modelValue', false);
    emit('created');
  } catch (e) {
    error.value = e.message;
  } finally {
    submitting.value = false;
  }
}

watch(() => props.modelValue, (open) => {
  if (open) {
    reset();
    loadWarehouses();
  }
});
</script>

<style scoped>
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin-bottom: 14px;
}
</style>
```

- [ ] **Step 2: 实现收货管理视图**

```vue
<template>
  <div class="biz-page">
    <section class="panel">
      <div class="panel-head">
        <div>
          <p class="kicker">Goods receipt</p>
          <h3 class="panel-title">收货管理</h3>
          <p class="panel-sub">草稿收货单过账后才会增加库存与采购行已收数量。</p>
        </div>
        <div class="biz-toolbar">
          <el-select v-model="status" size="small" style="width: 140px" @change="load">
            <el-option label="全部状态" value="" />
            <el-option label="草稿" value="DRAFT" />
            <el-option label="已过账" value="POSTED" />
          </el-select>
          <el-input v-model="keyword" size="small" style="width: 220px"
                    placeholder="收货单 / 采购单 / 供应商" clearable @keyup.enter="load" />
          <el-button size="small" :loading="loading" @click="load">刷新</el-button>
        </div>
      </div>

      <p v-if="error" class="error-text">{{ error }}</p>

      <el-table v-loading="loading" :data="receipts" size="small" border highlight-current-row
                @row-click="(row) => openDetail(row.id)">
        <el-table-column prop="grnNo" label="收货单号" width="210" show-overflow-tooltip />
        <el-table-column prop="poNo" label="采购单号" width="190" show-overflow-tooltip />
        <el-table-column prop="supplierName" label="供应商" min-width="150" />
        <el-table-column prop="receiptDate" label="收货日期" width="110" />
        <el-table-column prop="warehouseName" label="仓库" width="120" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'POSTED' ? 'success' : 'info'" size="small">
              {{ row.status === 'POSTED' ? '已过账' : '草稿' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="收货数量" width="110" align="right">
          <template #default="{ row }">{{ num(row.receivedQty) }}</template>
        </el-table-column>
        <el-table-column label="收货金额" width="130" align="right">
          <template #default="{ row }">{{ money(row.receivedAmount) }}</template>
        </el-table-column>
        <el-table-column label="来源" width="90">
          <template #default="{ row }">
            <span class="muted">{{ row.createdByAgent ? 'Agent' : '人工' }}</span>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="!loading && !receipts.length" class="empty-state">没有收货单</div>
    </section>

    <el-drawer v-model="detailVisible" size="600px" :title="detail?.head?.grnNo || '收货单详情'">
      <div v-if="detail" class="detail-body">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="采购单">{{ detail.head.poNo }}</el-descriptions-item>
          <el-descriptions-item label="供应商">{{ detail.head.supplierName }}</el-descriptions-item>
          <el-descriptions-item label="收货日期">{{ detail.head.receiptDate }}</el-descriptions-item>
          <el-descriptions-item label="仓库">{{ detail.head.warehouseName }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            {{ detail.head.status === 'POSTED' ? '已过账' : '草稿' }}
          </el-descriptions-item>
          <el-descriptions-item label="收货金额">{{ money(detail.head.receivedAmount) }}</el-descriptions-item>
        </el-descriptions>

        <div class="biz-toolbar">
          <el-button v-if="detail.head.status === 'DRAFT'" type="primary" size="small"
                     :loading="posting" @click="post">过账</el-button>
          <el-button size="small" @click="askAgent(detail.head.grnNo)">问 Agent</el-button>
        </div>

        <el-table :data="detail.lines" size="small" border>
          <el-table-column prop="materialCode" label="物料编码" width="110" />
          <el-table-column prop="materialName" label="物料名称" min-width="150" />
          <el-table-column label="数量" width="90" align="right">
            <template #default="{ row }">{{ num(row.qty) }}</template>
          </el-table-column>
          <el-table-column prop="batchNo" label="批次号" width="180" />
          <el-table-column label="单价" width="100" align="right">
            <template #default="{ row }">{{ num(row.unitPrice) }}</template>
          </el-table-column>
          <el-table-column label="金额" width="110" align="right">
            <template #default="{ row }">{{ money(row.amount) }}</template>
          </el-table-column>
        </el-table>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { getReceipt, listReceipts, postGrn } from '../api';
import { askAgent } from '../workbenchState';

const props = defineProps({ session: { type: Object, required: true } });

const receipts = ref([]);
const loading = ref(false);
const error = ref('');
const status = ref('');
const keyword = ref('');

const detailVisible = ref(false);
const detail = ref(null);
const posting = ref(false);

function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const data = await listReceipts(props.session.token, {
      status: status.value,
      keyword: keyword.value,
      limit: 100
    });
    receipts.value = data.items || [];
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

async function openDetail(id) {
  try {
    detail.value = await getReceipt(props.session.token, id);
    detailVisible.value = true;
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function post() {
  posting.value = true;
  try {
    await postGrn(props.session.token, detail.value.head.id);
    ElMessage.success('已过账，库存已更新');
    await openDetail(detail.value.head.id);
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    posting.value = false;
  }
}

onMounted(load);
</script>

<style scoped>
.detail-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
</style>
```

- [ ] **Step 3: 构建验证**

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`

---

## Task 19: 库存查询视图

**Files:**
- Create: `desktop/src/views/InventoryView.vue`

- [ ] **Step 1: 实现视图**

```vue
<template>
  <div class="biz-page">
    <section class="panel">
      <div class="panel-head">
        <div>
          <p class="kicker">Inventory</p>
          <h3 class="panel-title">库存查询</h3>
          <p class="panel-sub">批次视图看库龄与金额，流水视图看每一次出入库的来源单据。</p>
        </div>
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      </div>

      <div class="biz-kpi-row">
        <div class="metric">
          <span class="metric-label">在库批次</span>
          <strong class="metric-value">{{ summary.batchCount }}</strong>
          <span class="metric-note">数量大于 0</span>
        </div>
        <div class="metric">
          <span class="metric-label">物料种类</span>
          <strong class="metric-value">{{ summary.materialCount }}</strong>
          <span class="metric-note">按物料去重</span>
        </div>
        <div class="metric">
          <span class="metric-label">库存总额</span>
          <strong class="metric-value">{{ money(summary.totalAmount) }}</strong>
          <span class="metric-note">数量 × 单位成本</span>
        </div>
        <div class="metric danger">
          <span class="metric-label">呆滞批次</span>
          <strong class="metric-value">{{ summary.slowMovingCount }}</strong>
          <span class="metric-note">库龄 ≥ 180 天</span>
        </div>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div class="biz-toolbar">
          <el-radio-group v-model="mode" size="small" @change="load">
            <el-radio-button value="batch">批次库存</el-radio-button>
            <el-radio-button value="movement">库存流水</el-radio-button>
          </el-radio-group>
          <el-input v-model="keyword" size="small" style="width: 200px"
                    placeholder="物料编码或名称" clearable @keyup.enter="load" />
          <el-select v-if="mode === 'batch'" v-model="warehouseCode" size="small"
                     style="width: 170px" clearable placeholder="全部仓库" @change="load">
            <el-option v-for="item in warehouses" :key="item.code"
                       :label="`${item.code} · ${item.name}`" :value="item.code" />
          </el-select>
          <el-select v-else v-model="moveType" size="small" style="width: 140px"
                     clearable placeholder="全部类型" @change="load">
            <el-option label="入库" value="IN" />
            <el-option label="出库" value="OUT" />
            <el-option label="调整" value="ADJ" />
          </el-select>
        </div>
      </div>

      <p v-if="error" class="error-text">{{ error }}</p>

      <el-table v-if="mode === 'batch'" v-loading="loading" :data="batches" size="small" border>
        <el-table-column prop="materialCode" label="物料编码" width="110" />
        <el-table-column prop="materialName" label="物料名称" min-width="150" />
        <el-table-column prop="spec" label="规格" width="120" />
        <el-table-column prop="warehouseName" label="仓库" width="110" />
        <el-table-column prop="batchNo" label="批次号" width="190" show-overflow-tooltip />
        <el-table-column label="在库数量" width="110" align="right">
          <template #default="{ row }">{{ num(row.qtyOnHand) }}</template>
        </el-table-column>
        <el-table-column label="单位成本" width="110" align="right">
          <template #default="{ row }">{{ num(row.unitCost) }}</template>
        </el-table-column>
        <el-table-column label="金额" width="120" align="right">
          <template #default="{ row }">{{ money(row.amount) }}</template>
        </el-table-column>
        <el-table-column prop="inDate" label="入库日期" width="110" />
        <el-table-column label="库龄" width="90" align="right">
          <template #default="{ row }">
            <el-tag :type="row.ageDays >= 180 ? 'danger' : 'info'" size="small">
              {{ row.ageDays }} 天
            </el-tag>
          </template>
        </el-table-column>
      </el-table>

      <el-table v-else v-loading="loading" :data="movements" size="small" border>
        <el-table-column prop="occurredAt" label="发生时间" width="200" show-overflow-tooltip />
        <el-table-column prop="materialCode" label="物料编码" width="110" />
        <el-table-column prop="materialName" label="物料名称" min-width="150" />
        <el-table-column prop="warehouseName" label="仓库" width="110" />
        <el-table-column label="类型" width="80">
          <template #default="{ row }">
            <el-tag :type="row.moveType === 'IN' ? 'success' : 'info'" size="small">
              {{ moveLabel(row.moveType) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="数量" width="100" align="right">
          <template #default="{ row }">{{ num(row.qty) }}</template>
        </el-table-column>
        <el-table-column label="金额" width="120" align="right">
          <template #default="{ row }">{{ money(row.amount) }}</template>
        </el-table-column>
        <el-table-column label="来源" width="150">
          <template #default="{ row }">
            {{ row.refType || '—' }} {{ row.refId ? `#${row.refId}` : '' }}
          </template>
        </el-table-column>
      </el-table>

      <div v-if="!loading && !rows.length" class="empty-state">没有数据</div>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import {
  getStockSummary, listMasterWarehouses, listStockBatches, listStockMovements
} from '../api';

const props = defineProps({ session: { type: Object, required: true } });

const loading = ref(false);
const error = ref('');
const mode = ref('batch');
const keyword = ref('');
const warehouseCode = ref('');
const moveType = ref('');
const batches = ref([]);
const movements = ref([]);
const warehouses = ref([]);
const summary = reactive({
  batchCount: 0,
  materialCount: 0,
  totalAmount: 0,
  slowMovingCount: 0
});

const rows = computed(() => (mode.value === 'batch' ? batches.value : movements.value));

function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
}

function num(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

function moveLabel(value) {
  if (value === 'IN') return '入库';
  if (value === 'OUT') return '出库';
  return '调整';
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    if (mode.value === 'batch') {
      const data = await listStockBatches(props.session.token, {
        keyword: keyword.value,
        warehouseCode: warehouseCode.value,
        limit: 200
      });
      batches.value = data.items || [];
    } else {
      const data = await listStockMovements(props.session.token, {
        keyword: keyword.value,
        moveType: moveType.value,
        limit: 200
      });
      movements.value = data.items || [];
    }
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

async function loadSummary() {
  try {
    const data = await getStockSummary(props.session.token);
    Object.assign(summary, data);
  } catch (e) {
    error.value = e.message;
  }
}

async function loadWarehouses() {
  try {
    const data = await listMasterWarehouses(props.session.token);
    warehouses.value = data.items || [];
  } catch {
    warehouses.value = [];
  }
}

onMounted(() => {
  loadSummary();
  loadWarehouses();
  load();
});
</script>
```

- [ ] **Step 2: 构建验证**

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`

---

## Task 20: 应付视图适配中间区

**Files:**
- Modify: `desktop/src/views/ApView.vue:2`（根节点 class）
- Modify: `desktop/src/views/ApView.vue:303`（props 与 watch）

- [ ] **Step 1: 根节点改为填充式布局**

把第 2 行：

```html
  <div class="ap page">
```

改为：

```html
  <div class="ap biz-page">
```

- [ ] **Step 2: 增加工作台跳转联动**

把第 296 行：

```js
import { computed, onMounted, reactive, ref } from 'vue';
```

改为：

```js
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { bizNav } from '../workbenchState';
```

在 `loadDetail` 函数之后追加：

```js
watch(() => bizNav.invoiceFocusTick, () => {
  if (!bizNav.invoiceFocusId) return;
  status.value = '';
  loadInvoices().then(() => loadDetail(bizNav.invoiceFocusId));
});
```

> `loadInvoices` 需要返回 Promise。若当前实现没有 `return`，把函数体改为 `async function loadInvoices() { ... }` 并在末尾返回；若已是 async，直接调用即可。

- [ ] **Step 3: 构建验证**

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`

---

## Task 21: 三个对话视图的紧凑模式与追踪预填

**Files:**
- Modify: `desktop/src/views/ChatView.vue:96`
- Modify: `desktop/src/views/AssistantView.vue:113`
- Modify: `desktop/src/views/TrackView.vue:200`

- [ ] **Step 1: `ChatView` 增加 compact**

把：

```js
const props = defineProps({ session: { type: Object, required: true } });
```

改为：

```js
const props = defineProps({
  session: { type: Object, required: true },
  compact: { type: Boolean, default: false }
});
```

模板根节点改为：

```html
  <div class="chat" :class="{ compact }">
```

在 `<style scoped>` 末尾追加：

```css
.chat.compact .chat-body {
  padding: 14px 12px 28px;
}

.chat.compact .chat-body > * + * {
  margin-top: 12px;
}

.chat.compact .ask-panel {
  padding: 16px 14px 14px;
  border-radius: var(--radius);
}

.chat.compact .ask-panel h2 {
  font-size: 18px;
}

.chat.compact .ask {
  flex-direction: column;
  align-items: stretch;
}

.chat.compact .idle-strip {
  display: none;
}
```

- [ ] **Step 2: `AssistantView` 增加 compact**

把：

```js
const props = defineProps({ session: { type: Object, required: true } });
```

改为：

```js
const props = defineProps({
  session: { type: Object, required: true },
  compact: { type: Boolean, default: false }
});
```

模板根节点改为：

```html
  <div class="assistant" :class="{ compact }">
```

在 `<style scoped>` 末尾追加：

```css
.assistant.compact .intro {
  padding: 18px 14px;
}

.assistant.compact .intro h2 {
  font-size: 20px;
}

.assistant.compact .assistant-body {
  padding: 14px 12px 28px;
}

.assistant.compact .msg {
  gap: 8px;
}
```

> 若 `.assistant-body`、`.intro`、`.msg` 在 scoped 样式中已有 padding/gap 定义，本段会覆盖它们；不需要删原规则。

- [ ] **Step 3: `TrackView` 增加 compact 与 prefill**

把：

```js
const props = defineProps({ session: { type: Object, required: true } });
```

改为：

```js
const props = defineProps({
  session: { type: Object, required: true },
  compact: { type: Boolean, default: false },
  prefill: { type: String, default: '' }
});
```

模板根节点改为：

```html
  <div class="track biz-page" :class="{ compact }">
```

在 `import` 区补 `watch`（若已导入则跳过）：

```js
import { computed, ref, watch } from 'vue';
```

在 `submit` 函数之后追加：

```js
watch(() => props.prefill, (value) => {
  if (value) targetRef.value = value;
}, { immediate: true });
```

在 `<style scoped>` 末尾追加：

```css
.track.compact {
  padding: 14px 12px 28px;
}

.track.compact .track-form {
  grid-template-columns: 1fr;
}

.track.compact .idle-flow {
  display: none;
}

.track.compact .form-note {
  display: none;
}
```

- [ ] **Step 4: 构建验证**

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`

---

## Task 22: Agent 停靠栏组件

**Files:**
- Create: `desktop/src/components/AgentDock.vue`

- [ ] **Step 1: 实现组件**

```vue
<template>
  <aside class="agent-dock" :class="`is-${agentDock.mode}`">
    <div v-if="agentDock.mode === 'collapsed'" class="collapsed-body">
      <button v-for="item in tabs" :key="item.key" type="button" class="agent-dock-icon"
              :title="item.label" @click="openTab(item.key)">{{ item.short }}</button>
      <el-dropdown trigger="click" @command="emit('open-overlay', $event)">
        <button type="button" class="agent-dock-icon" title="更多">＋</button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="entry">单据录入</el-dropdown-item>
            <el-dropdown-item command="entry-chat">对话录入</el-dropdown-item>
            <el-dropdown-item command="supplier-risk">供应商风险</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
      <button type="button" class="agent-dock-icon" title="展开"
              @click="agentDock.mode = 'normal'">»</button>
    </div>

    <template v-else>
      <div class="agent-dock-head">
        <div class="agent-dock-tabs">
          <button v-for="item in tabs" :key="item.key" type="button"
                  class="agent-dock-tab" :class="{ active: agentDock.tab === item.key }"
                  @click="agentDock.tab = item.key">{{ item.label }}</button>
        </div>
        <div class="agent-dock-actions">
          <el-dropdown trigger="click" @command="emit('open-overlay', $event)">
            <button type="button" class="agent-dock-icon" title="更多场景">＋</button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="entry">单据录入</el-dropdown-item>
                <el-dropdown-item command="entry-chat">对话录入</el-dropdown-item>
                <el-dropdown-item command="supplier-risk">供应商风险</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <button type="button" class="agent-dock-icon" title="展宽"
                  @click="agentDock.mode = agentDock.mode === 'wide' ? 'normal' : 'wide'">
            {{ agentDock.mode === 'wide' ? '⇤' : '⇥' }}
          </button>
          <button type="button" class="agent-dock-icon" title="收起"
                  @click="agentDock.mode = 'collapsed'">»</button>
        </div>
      </div>

      <div class="agent-dock-body">
        <ChatView v-show="agentDock.tab === 'chat'" :session="session" compact />
        <AssistantView v-show="agentDock.tab === 'assistant'" :session="session" compact />
        <TrackView v-show="agentDock.tab === 'track'" :session="session" compact
                   :prefill="agentDock.pendingTarget" />
      </div>
    </template>
  </aside>
</template>

<script setup>
import ChatView from '../views/ChatView.vue';
import AssistantView from '../views/AssistantView.vue';
import TrackView from '../views/TrackView.vue';
import { agentDock } from '../workbenchState';

defineProps({ session: { type: Object, required: true } });
const emit = defineEmits(['open-overlay']);

const tabs = [
  { key: 'chat', short: '问', label: '问数' },
  { key: 'assistant', short: '助', label: '助手' },
  { key: 'track', short: '追', label: '追踪' }
];

function openTab(key) {
  agentDock.tab = key;
  agentDock.mode = 'normal';
}
</script>

<style scoped>
.collapsed-body {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding-top: 18px;
}
</style>
```

- [ ] **Step 2: 构建验证**

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`

---

## Task 23: 应用外壳重写

**Files:**
- Modify: `desktop/src/App.vue`（整体替换模板与脚本，保留 Login 流程）

- [ ] **Step 1: 替换 `<template>`**

```html
<template>
  <LoginView v-if="!session" @logged-in="onLoggedIn" />
  <div v-else class="shell">
    <aside class="rail">
      <div class="brand">
        <div class="brand-mark" aria-hidden="true">
          <span>E</span><i>/</i><span>A</span>
        </div>
        <div class="brand-copy">
          <strong>ERP Agent</strong>
          <span>采购业务控制台</span>
        </div>
      </div>

      <nav class="rail-nav" aria-label="主导航">
        <button v-for="item in tabs" :key="item.key" type="button"
                class="nav-item" :class="{ active: bizNav.tab === item.key }"
                :aria-current="bizNav.tab === item.key ? 'page' : undefined"
                @click="bizNav.tab = item.key">
          <span class="nav-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
                 stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
              <path v-for="(d, i) in item.paths" :key="i" :d="d" />
            </svg>
          </span>
          <span class="nav-label">{{ item.label }}</span>
          <span class="nav-index">{{ item.index }}</span>
        </button>
      </nav>

      <div class="rail-foot">
        <div class="rail-user">
          <span class="avatar">{{ initials }}</span>
          <span class="rail-user-copy">
            <strong>{{ session.nickName }}</strong>
            <small>{{ scopeLabel }}</small>
          </span>
        </div>
        <button type="button" class="logout" @click="onLogout">退出</button>
      </div>
    </aside>

    <div class="workspace">
      <header class="topbar">
        <div class="page-heading">
          <p class="kicker">{{ current.kicker }}</p>
          <h1>{{ current.label }}</h1>
          <p class="page-desc">{{ current.desc }}</p>
        </div>

        <div class="top-meta">
          <span class="meta-date">{{ today }}</span>
          <span class="meta-pill">{{ scopeLabel }}</span>
          <span class="meta-readonly"><i></i>只读智能层</span>
        </div>

        <nav class="compact-nav" aria-label="主导航">
          <button v-for="item in tabs" :key="item.key" type="button"
                  :class="{ active: bizNav.tab === item.key }"
                  @click="bizNav.tab = item.key">{{ item.label }}</button>
        </nav>
      </header>

      <div class="stage">
        <div class="biz-split">
          <main class="biz-main">
            <WorkbenchView v-if="bizNav.tab === 'workbench'" :session="session"
                           @open-overlay="openOverlay" />
            <PurchaseOrderView v-else-if="bizNav.tab === 'purchase'" :session="session" />
            <ReceiptView v-else-if="bizNav.tab === 'receipt'" :session="session" />
            <InventoryView v-else-if="bizNav.tab === 'inventory'" :session="session" />
            <ApView v-else :session="session" />
          </main>
          <AgentDock :session="session" @open-overlay="openOverlay" />
        </div>
      </div>
    </div>

    <el-dialog v-model="overlayVisible" :title="overlayTitle" width="92%" top="4vh"
               destroy-on-close class="workspace-dialog">
      <EntryView v-if="overlayKey === 'entry'" :session="session" />
      <EntryChatView v-else-if="overlayKey === 'entry-chat'" :session="session" />
      <SupplierRiskView v-else-if="overlayKey === 'supplier-risk'" :session="session" />
    </el-dialog>
  </div>
</template>
```

- [ ] **Step 2: 替换 `<script setup>`**

```js
import { computed, onMounted, ref } from 'vue';
import LoginView from './views/LoginView.vue';
import WorkbenchView from './views/WorkbenchView.vue';
import PurchaseOrderView from './views/PurchaseOrderView.vue';
import ReceiptView from './views/ReceiptView.vue';
import InventoryView from './views/InventoryView.vue';
import ApView from './views/ApView.vue';
import EntryView from './views/EntryView.vue';
import EntryChatView from './views/EntryChatView.vue';
import SupplierRiskView from './views/SupplierRiskView.vue';
import AgentDock from './components/AgentDock.vue';
import { bizNav } from './workbenchState';
import { initBackend } from './api';

const tabs = [
  {
    key: 'workbench', index: '01', label: '工作台', kicker: 'Overview',
    desc: '采购、收货、库存与应付的当期状态，以及需要今天处理的待办。',
    paths: ['M4 4h7v7H4z', 'M13 4h7v7h-7z', 'M4 13h7v7H4z', 'M13 13h7v7h-7z']
  },
  {
    key: 'purchase', index: '02', label: '采购订单', kicker: 'Purchase order',
    desc: '新建、审批采购单，并从这里生成收货单草稿。',
    paths: ['M5 4h14v16H5z', 'M9 8h6', 'M9 12h6', 'M9 16h4']
  },
  {
    key: 'receipt', index: '03', label: '收货管理', kicker: 'Goods receipt',
    desc: '草稿收货单过账后才会计入库存与采购已收数量。',
    paths: ['M12 3v11', 'M8 10l4 4 4-4', 'M4 17v3h16v-3']
  },
  {
    key: 'inventory', index: '04', label: '库存查询', kicker: 'Inventory',
    desc: '批次库龄与金额，以及每一次出入库的来源单据。',
    paths: ['M4 7l8-4 8 4-8 4-8-4z', 'M4 12l8 4 8-4', 'M4 17l8 4 8-4']
  },
  {
    key: 'ap', index: '05', label: '应付发票', kicker: 'AP reconciliation',
    desc: '发票三单匹配、差异放行与暂估计提，阈值由确定性代码判定。',
    paths: ['M6 3h9l3 3v15H6z', 'M9 9h6', 'M9 13h6', 'M9 17h4']
  }
];

const OVERLAY_TITLES = {
  entry: '单据录入',
  'entry-chat': '对话录入',
  'supplier-risk': '供应商风险'
};

const session = ref(null);
const overlayVisible = ref(false);
const overlayKey = ref('');

const current = computed(() => tabs.find((item) => item.key === bizNav.tab) || tabs[0]);
const overlayTitle = computed(() => OVERLAY_TITLES[overlayKey.value] || '');

const scopeLabel = computed(() => {
  const value = session.value;
  if (!value) return '';
  if (value.dataScope === 'all') return '全部数据权限';
  const ids = (value.deptIds || []).join(' · ');
  return ids ? `部门 ${ids}` : '未分配部门';
});

const initials = computed(() => {
  const name = session.value?.nickName || session.value?.userName || '?';
  return String(name).slice(0, 1).toUpperCase();
});

const today = computed(() => {
  const value = new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit'
  }).format(new Date());
  return value.replace(/\//g, '.');
});

onMounted(initBackend);

function onLoggedIn(value) {
  session.value = value;
  bizNav.tab = 'workbench';
}

function onLogout() {
  session.value = null;
  bizNav.tab = 'workbench';
}

function openOverlay(key) {
  overlayKey.value = key;
  overlayVisible.value = true;
}
</script>
```

- [ ] **Step 3: 保留原有 `<style scoped>`，只调整两处**

1. `.stage` 保持 `flex: 1; min-height: 0; position: relative; overflow: hidden;`，无需改动。
2. 删除或保留 `.compact-nav` 相关规则均可；其余 rail/topbar 样式继续沿用。

- [ ] **Step 4: 构建验证**

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`，无未解析组件

---

## Task 24: 端到端验收

**Files:** 无新增

- [ ] **Step 1: 启动依赖与后端**

```powershell
cd deploy
docker compose up -d postgres rabbitmq
cd ..
mvn -f erp/pom.xml -q -DskipTests package
java -jar erp/erp-admin/target/erp-admin-1.0.0.jar
```

Expected: 端口 8080 启动成功。

- [ ] **Step 2: 启动 agent-svc 与前端**

```powershell
cd agent-svc
uvicorn app.main:app --port 8000
```

```powershell
cd desktop
npm run dev:renderer
```

Expected: Vite 在 127.0.0.1:5173 启动。

- [ ] **Step 3: 按验收清单逐条验证**

| # | 操作 | 期望 |
|---|---|---|
| 1 | 登录 admin / admin123 | 默认进入工作台，6 个 KPI 有数据 |
| 2 | 左栏 | 只有 5 个业务入口，无整页 AI 页签 |
| 3 | 右栏 | 默认 400px，可收起、可展宽；三个页签切换不丢对话 |
| 4 | 新建采购单 | 2 行提交后列表出现 DRAFT；审批后变 APPROVED |
| 5 | 生成收货单 | 可收数量正确；生成后为 DRAFT；过账后变 POSTED |
| 6 | 库存页 | 能查到新入库批次，库龄与金额正确 |
| 7 | 库存流水 | 有对应 IN 记录，来源为 GRN |
| 8 | 应付页 | 列表、详情、放行、暂估与重构前一致 |
| 9 | 采购单详情「问 Agent」 | 右栏切到追踪页签，单号已填入，未自动提交 |
| 10 | 更多 → 单据录入 / 对话录入 / 供应商风险 | 全屏弹层打开，功能正常 |

- [ ] **Step 4: 全量回归**

Run: `mvn -f erp/pom.xml -q test`
Expected: BUILD SUCCESS

Run: `npm --prefix desktop run build:renderer`
Expected: `built in ...`

---

## Task 25: 文档更新

**Files:**
- Modify: `README.md`
- Modify: `docs/architecture.md`

- [ ] **Step 1: 更新 README 的「功能总览」与「目录结构」**

在「功能总览」表格前补一段：

```markdown
桌面端采用「中间业务 + 右侧 Agent」的双层结构：中间是传统 ERP 业务（工作台、采购订单、
收货管理、库存查询、应付发票），右侧是常驻的 Agent 停靠栏（问数 / 助手 / 追踪），
单据录入、对话录入、供应商风险以全屏弹层打开。业务数据接口位于 `/api/biz/**`，
与 `/api/agent/**` 分属两条通道。
```

在「目录结构」的 `desktop/` 行替换为：

```
├─ desktop/                 # Electron + Vue3 桌面客户端（业务主体 + 右侧 Agent 停靠栏）
```

- [ ] **Step 2: 更新 architecture.md 的桌面端章节**

把「1.1 桌面端（desktop/）」整节替换为：

```markdown
### 1.1 桌面端（desktop/）

Electron + Vue 3 + Element Plus + Vite，是唯一客户端（不提供独立 Web 端）。界面分两层：

- **中间业务主体**：工作台、采购订单、收货管理、库存查询、应付发票五个视图，数据来自
  `/api/biz/**`（查询）与既有 `/api/po/{id}/approve`、`/api/grn/{id}/post`（写操作）。
- **右侧 Agent 停靠栏**：常驻停靠，承载问数、采购助手、业务追踪三个场景；单据录入、
  对话录入、供应商风险以全屏弹层承载。停靠栏可折叠、可展宽，状态收敛在
  `desktop/src/workbenchState.js`。

业务详情提供「问 Agent」入口：把单号预填到追踪页签，但不自动提交，是否发起由用户决定。
Electron 主进程仍只负责窗口与 `erp:backend-url` IPC；渲染层直连 Java API。
```

- [ ] **Step 3: 文档检查**

Run: `git diff --stat`
Expected: 只出现本计划涉及的文件；README 与 architecture.md 变更符合上两步

---

## 自检结果

**Spec 覆盖**

| Spec 章节 | 对应任务 |
|---|---|
| 4.1 应用外壳 | Task 23 |
| 4.2 工作台 / 采购订单 / 收货管理 / 库存查询 / 应付 | Task 16 / 17 / 18 / 19 / 20 |
| 4.3 Agent 停靠栏 | Task 22 |
| 4.4 跨组件联动 | Task 14（状态）+ 17/18（问 Agent）+ 20（发票焦点）+ 21（prefill） |
| 4.5 api.js | Task 14 |
| 5.1 分层 | Task 1–13 |
| 5.2 查询 API | Task 2–9 |
| 5.3 写入 API | Task 10–13 |
| 5.4 数据权限 | Task 1 + 各服务空部门拒绝分支 |
| 5.5 错误映射 | Task 1（`BizExceptionHandler`）+ Task 11 测试 |
| 6 测试策略 | 各任务内联测试；Task 24 全量回归 |
| 7 文件清单 | 本文件「文件结构」 |
| 8 验收标准 | Task 24 |
| 9 风险与权衡 | 已落到具体实现（横向滚动、单号取号、主数据不过滤） |

**与 spec 的两处偏差（实现需要，已在此声明）**

1. 新增 `BizExceptionHandler`，用于把领域异常统一映射为 404 / 409 / 422，避免 5 个 Controller 重复 try/catch。
2. 新增 `desktop/src/workbenchState.js`，同时承载业务页签焦点与 Agent 停靠栏状态；对应 spec 4.4 的 `agentDock.js`，命名合并。

**类型一致性**

- `PoQueryService.Page<T>` 与 `GrnQueryService.Page<T>` 各自定义，Controller 只读 `items()/total()`。
- `BizScopeSupport.scope()` 在全部服务中统一语义：`null` = 全部数据，空列表 = 拒绝。
- 前端 `listPurchaseOrders` 等函数名与 `api.js` 导出一致；`postPoApprove`、`postGrn` 复用既有命名。
