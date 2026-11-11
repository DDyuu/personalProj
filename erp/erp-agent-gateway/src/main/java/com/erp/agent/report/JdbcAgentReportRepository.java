package com.erp.agent.report;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.PreparedStatementSetter;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

import java.sql.Array;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Types;
import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Repository
public class JdbcAgentReportRepository {

    private static final ObjectMapper JSON = new ObjectMapper();

    private static final RowMapper<Map<String, Object>> ROW_MAPPER = (rs, i) -> {
        Map<String, Object> row = new HashMap<>();
        row.put("id", rs.getLong("id"));
        row.put("runId", uuidAsString(rs, "run_id"));
        row.put("eventId", uuidAsString(rs, "event_id"));
        row.put("eventType", rs.getString("event_type"));
        row.put("aggregateId", rs.getString("aggregate_id"));
        row.put("ruleCode", rs.getString("rule_code"));
        row.put("severity", rs.getString("severity"));
        row.put("finding", rs.getString("finding"));
        row.put("evidence", rs.getString("evidence"));
        row.put("hypotheses", rs.getString("hypotheses"));
        row.put("suggestedAction", rs.getString("suggested_action"));
        Array roles = rs.getArray("visible_to_roles");
        row.put("visibleToRoles", roles == null ? List.of() : List.of((String[]) roles.getArray()));
        Object createdAt = rs.getObject("created_at");
        row.put("createdAt", createdAt == null ? null : createdAt.toString());
        return row;
    };

    private final JdbcTemplate jdbc;

    public JdbcAgentReportRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 幂等落库：同一 (event_id, rule_code, aggregate_id) 只保留首份报告。返回是否新插入。 */
    public boolean insert(Map<String, Object> report) {
        int inserted = jdbc.update(
                "INSERT INTO erp.agent_report (run_id, event_id, event_type, aggregate_id, "
                        + "rule_code, severity, finding, evidence, hypotheses, suggested_action, "
                        + "visible_to_roles) VALUES (?::uuid, ?::uuid, ?, ?, ?, ?, ?, ?::jsonb, "
                        + "?::jsonb, ?, ?) "
                        + "ON CONFLICT (event_id, rule_code, aggregate_id) DO NOTHING",
                (PreparedStatementSetter) ps -> {
                    setUuid(ps, 1, report.get("runId"));
                    setUuid(ps, 2, report.get("eventId"));
                    ps.setObject(3, report.get("eventType"));
                    ps.setObject(4, report.get("aggregateId"));
                    ps.setObject(5, report.get("ruleCode"));
                    ps.setObject(6, report.getOrDefault("severity", "warn"));
                    ps.setObject(7, report.get("finding"));
                    ps.setObject(8, toJson(report.get("evidence")));
                    ps.setObject(9, toJson(report.get("hypotheses")));
                    ps.setObject(10, report.get("suggestedAction"));
                    ps.setArray(11, textArray(ps, report.get("visibleToRoles")));
                });
        return inserted > 0;
    }

    public Map<String, Object> findById(long id) {
        List<Map<String, Object>> rows = jdbc.query(
                "SELECT * FROM erp.agent_report WHERE id = ?", ROW_MAPPER, id);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public List<Map<String, Object>> findRecent(String role, int limit) {
        return jdbc.query(
                "SELECT * FROM erp.agent_report "
                        + "WHERE cardinality(visible_to_roles) = 0 OR ? = ANY(visible_to_roles) "
                        + "ORDER BY created_at DESC LIMIT ?",
                ROW_MAPPER, role, Math.min(Math.max(limit, 1), 100));
    }

    private static String uuidAsString(ResultSet rs, String column) throws SQLException {
        UUID uuid = rs.getObject(column, UUID.class);
        return uuid == null ? null : uuid.toString();
    }

    private static void setUuid(PreparedStatement ps, int index, Object value) throws SQLException {
        if (value == null) {
            ps.setNull(index, Types.OTHER);
            return;
        }
        ps.setObject(index, value instanceof UUID uuid ? uuid : UUID.fromString(value.toString()));
    }

    private static Array textArray(PreparedStatement ps, Object value) throws SQLException {
        List<String> roles = value instanceof Collection<?> collection
                ? collection.stream().map(String::valueOf).toList()
                : List.of();
        return ps.getConnection().createArrayOf("text", roles.toArray());
    }

    private static String toJson(Object value) {
        if (value == null) {
            return "[]";
        }
        if (value instanceof String text) {
            return text;
        }
        try {
            return JSON.writeValueAsString(value);
        } catch (JsonProcessingException e) {
            throw new IllegalArgumentException("report json field is not serializable", e);
        }
    }
}
