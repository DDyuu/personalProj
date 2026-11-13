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
