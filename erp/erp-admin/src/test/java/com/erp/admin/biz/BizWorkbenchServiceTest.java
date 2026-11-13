package com.erp.admin.biz;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.jdbc.core.JdbcTemplate;

import java.math.BigDecimal;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.atLeast;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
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
                .thenAnswer(inv -> {
                    String sql = inv.getArgument(0);
                    if (sql.contains("FROM erp.st_batch")) return new BigDecimal("1234.56");
                    if (sql.contains("ai.status = 'EXCEPTION'")) return 2;
                    if (sql.contains("ai.status IN ('VARIANCE', 'EXCEPTION')")) return 4;
                    if (sql.contains("r.status = 'DRAFT'")) return 1;
                    if (sql.contains("o.status = 'APPROVED'")) return 2;
                    if (sql.contains("o.status = 'DRAFT'")) return 3;
                    return 0;
                });
        when(jdbc.query(anyString(), any(org.springframework.jdbc.core.RowMapper.class),
                any(Object[].class))).thenReturn(List.of());

        BizWorkbenchService.Workbench view = service.load(null);

        assertThat(view.kpi().pendingPoCount()).isEqualTo(3);
        assertThat(view.kpi().openPoCount()).isEqualTo(2);
        assertThat(view.kpi().draftGrnCount()).isEqualTo(1);
        assertThat(view.kpi().stockAmount()).isEqualByComparingTo(new BigDecimal("1234.56"));
        assertThat(view.kpi().pendingInvoiceCount()).isEqualTo(4);
        assertThat(view.kpi().exceptionInvoiceCount()).isEqualTo(2);

        ArgumentCaptor<String> sqlCaptor = ArgumentCaptor.forClass(String.class);
        verify(jdbc, atLeast(6))
                .queryForObject(sqlCaptor.capture(), any(Class.class), any(Object[].class));
        assertThat(sqlCaptor.getAllValues()).anyMatch(sql ->
                sql.contains("ai.status IN ('VARIANCE', 'EXCEPTION')")
                        && sql.contains("approved_at IS NULL"));
    }
}
