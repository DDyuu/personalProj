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
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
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

        org.mockito.ArgumentCaptor<Object[]> insertArgs =
                org.mockito.ArgumentCaptor.forClass(Object[].class);
        verify(jdbc).update(contains("INSERT INTO erp.po_order"), insertArgs.capture());
        assertThat(insertArgs.getValue()).contains(7L, 2L);
    }

}
