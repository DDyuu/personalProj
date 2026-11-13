package com.erp.base.master;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.jdbc.core.JdbcTemplate;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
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

        ArgumentCaptor<String> sql = ArgumentCaptor.forClass(String.class);
        verify(jdbc).query(sql.capture(), any(org.springframework.jdbc.core.RowMapper.class));
        assertThat(sql.getValue()).contains("status = 'ACTIVE'");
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
