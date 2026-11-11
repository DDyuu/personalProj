package com.erp.agent.report;

import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.PreparedStatementSetter;
import org.springframework.jdbc.core.RowMapper;

import java.sql.Array;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.Types;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class JdbcAgentReportRepositoryTest {

    private final JdbcTemplate jdbc = mock(JdbcTemplate.class);
    private final JdbcAgentReportRepository repository = new JdbcAgentReportRepository(jdbc);

    @Test
    void shouldBindNullRunIdAndEmptyRoles() throws Exception {
        when(jdbc.update(anyString(), any(PreparedStatementSetter.class))).thenReturn(1);

        Map<String, Object> report = new HashMap<>();
        report.put("eventId", "11111111-1111-1111-1111-111111111111");
        report.put("eventType", "erp.stock.snapshot");
        report.put("ruleCode", "R4_SLOW_MOVING");
        report.put("finding", "物料 M-0231 连续 3 个月零出库");
        report.put("evidence", List.of(Map.of("po", "PO-1")));
        report.put("visibleToRoles", List.of());

        assertThat(repository.insert(report)).isTrue();

        ArgumentCaptor<PreparedStatementSetter> captor =
                ArgumentCaptor.forClass(PreparedStatementSetter.class);
        verify(jdbc).update(anyString(), captor.capture());

        PreparedStatement ps = mock(PreparedStatement.class);
        Connection connection = mock(Connection.class);
        when(ps.getConnection()).thenReturn(connection);
        when(connection.createArrayOf(eq("text"), any())).thenReturn(mock(Array.class));

        captor.getValue().setValues(ps);

        verify(ps).setNull(1, Types.OTHER);
        verify(ps).setObject(2, UUID.fromString("11111111-1111-1111-1111-111111111111"));
        verify(ps).setObject(6, "warn");
        verify(ps).setObject(8, "[{\"po\":\"PO-1\"}]");
        verify(ps).setArray(eq(11), any());
    }

    @Test
    void shouldUseAggregateIdInConflictTarget() throws Exception {
        when(jdbc.update(anyString(), any(PreparedStatementSetter.class))).thenReturn(0);

        Map<String, Object> report = new HashMap<>();
        report.put("eventId", "11111111-1111-1111-1111-111111111111");
        report.put("eventType", "erp.stock.snapshot");
        report.put("aggregateId", "M-0231");
        report.put("ruleCode", "R4_SLOW_MOVING");
        report.put("finding", "物料 M-0231 连续 3 个月零出库");
        report.put("visibleToRoles", List.of("warehouse_manager"));

        assertThat(repository.insert(report)).isFalse();

        ArgumentCaptor<String> sql = ArgumentCaptor.forClass(String.class);
        ArgumentCaptor<PreparedStatementSetter> captor =
                ArgumentCaptor.forClass(PreparedStatementSetter.class);
        verify(jdbc).update(sql.capture(), captor.capture());

        assertThat(sql.getValue())
                .contains("ON CONFLICT (event_id, rule_code, aggregate_id) DO NOTHING");

        PreparedStatement ps = mock(PreparedStatement.class);
        Connection connection = mock(Connection.class);
        when(ps.getConnection()).thenReturn(connection);
        when(connection.createArrayOf(eq("text"), any())).thenReturn(mock(Array.class));

        captor.getValue().setValues(ps);

        verify(ps).setObject(4, "M-0231");
    }

    @Test
    void shouldMapRowsWithNullColumns() throws Exception {
        ResultSet rs = mock(ResultSet.class);
        when(rs.getLong("id")).thenReturn(7L);
        when(rs.getObject("run_id", UUID.class)).thenReturn(null);
        when(rs.getObject("event_id", UUID.class))
                .thenReturn(UUID.fromString("22222222-2222-2222-2222-222222222222"));
        when(rs.getString("event_type")).thenReturn("erp.grn.posted");
        when(rs.getString("aggregate_id")).thenReturn(null);
        when(rs.getString("rule_code")).thenReturn("R2_PRICE_DEVIATION");
        when(rs.getString("severity")).thenReturn("critical");
        when(rs.getString("finding")).thenReturn("行单价偏差 12%");
        when(rs.getString("evidence")).thenReturn("[]");
        when(rs.getString("hypotheses")).thenReturn("[]");
        when(rs.getString("suggested_action")).thenReturn(null);
        when(rs.getArray("visible_to_roles")).thenReturn(null);
        when(rs.getObject("created_at")).thenReturn(null);

        when(jdbc.query(anyString(), any(RowMapper.class), any(Object[].class)))
                .thenAnswer(invocation -> {
                    RowMapper<Map<String, Object>> mapper = invocation.getArgument(1);
                    return List.of(mapper.mapRow(rs, 0));
                });

        Map<String, Object> row = repository.findById(7L);

        assertThat(row)
                .containsEntry("id", 7L)
                .containsEntry("runId", null)
                .containsEntry("aggregateId", null)
                .containsEntry("suggestedAction", null)
                .containsEntry("visibleToRoles", List.of())
                .containsEntry("createdAt", null);
    }
}
