package com.erp.trade.grn;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;

import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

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

    @Test
    void shouldRejectUnknownPo() {
        when(jdbc.queryForList(contains("FROM erp.po_order"), any(Object[].class)))
                .thenReturn(List.of());
        GrnQueryService.CreateGrnRequest request = new GrnQueryService.CreateGrnRequest(
                java.time.LocalDate.of(2024, 1, 5), 1L,
                List.of(new GrnQueryService.CreateGrnLine(200L,
                        new java.math.BigDecimal("1"), null)));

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

    @Test
    void shouldCreateDraftWithoutTouchingReceivedQty() {
        when(jdbc.queryForList(contains("FROM erp.po_order"), any(Object[].class)))
                .thenReturn(List.of(Map.of("po_no", "PO-1", "status", "APPROVED", "dept_id", 2L)));
        when(jdbc.queryForList(contains("FROM erp.md_warehouse"), any(Object[].class)))
                .thenReturn(List.of(Map.of("id", 1L)));
        when(jdbc.queryForList(contains("FROM erp.po_line"), any(Object[].class)))
                .thenReturn(List.of(Map.of("id", 200L, "material_id", 10L,
                        "unit_price", new java.math.BigDecimal("150"),
                        "qty", new java.math.BigDecimal("100"),
                        "received_qty", new java.math.BigDecimal("40"))));
        when(jdbc.queryForObject(contains("nextval"), eq(Long.class))).thenReturn(7L);

        GrnQueryService.CreateGrnRequest request = new GrnQueryService.CreateGrnRequest(
                java.time.LocalDate.of(2024, 1, 5), 1L,
                List.of(new GrnQueryService.CreateGrnLine(200L,
                        new java.math.BigDecimal("60"), "")));

        GrnQueryService.GrnDetail detail = service.createFromPo(9L, request, 7L, null);

        assertThat(detail.head().grnNo()).isEqualTo("GRN-20240105-7");
        assertThat(detail.lines().get(0).batchNo()).isEqualTo("B-GRN-20240105-7-200");
        assertThat(detail.lines().get(0).amount())
                .isEqualByComparingTo(new java.math.BigDecimal("9000.00"));
        verify(jdbc, never()).update(contains("UPDATE erp.po_line SET received_qty"),
                any(), any());
    }

    @Test
    void shouldRejectWhenPoIsNotApproved() {
        when(jdbc.queryForList(contains("FROM erp.po_order"), any(Object[].class)))
                .thenReturn(List.of(Map.of("po_no", "PO-1", "status", "DRAFT", "dept_id", 2L)));

        GrnQueryService.CreateGrnRequest request = new GrnQueryService.CreateGrnRequest(
                java.time.LocalDate.of(2024, 1, 5), 1L,
                List.of(new GrnQueryService.CreateGrnLine(200L,
                        java.math.BigDecimal.ONE, null)));

        assertThatThrownBy(() -> service.createFromPo(9L, request, 7L, null))
                .isInstanceOf(IllegalStateException.class)
                .hasMessage("采购单未审批，不能生成收货单");
    }

    @Test
    void shouldRejectDuplicateLinesExceedingOpenQty() {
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
                                new java.math.BigDecimal("40"), null),
                        new GrnQueryService.CreateGrnLine(200L,
                                new java.math.BigDecimal("30"), null)));

        assertThatThrownBy(() -> service.createFromPo(9L, request, 7L, null))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("第 2 行数量超过可收数量（可收 60）");
    }
}
