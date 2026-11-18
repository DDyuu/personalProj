package com.erp.admin.approval;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.sql.Timestamp;
import java.util.List;
import java.util.Map;
import java.util.Optional;

@Repository
public class ApprovalRepository {

    /** jsonb 列统一转 text，避免 JDBC 返回 PGobject 导致 JSON 序列化成 {type,value}。 */
    private static final String COLUMNS =
            "id, source, permission_code, action_type, target_type, target_id, "
                    + "payload::text AS payload, payload_digest, reason, status, requested_by, "
                    + "decided_by, decided_at, decision_note, executed_at, "
                    + "execution_result::text AS execution_result, error, created_at, expires_at";

    private final JdbcTemplate jdbc;

    public ApprovalRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public long insert(String source,
                       String permissionCode,
                       String actionType,
                       String targetType,
                       String targetId,
                       String payloadJson,
                       String payloadDigest,
                       String reason,
                       long requestedBy,
                       Timestamp expiresAt) {
        Long id = jdbc.queryForObject(
                "INSERT INTO erp.approval_request "
                        + "(source, permission_code, action_type, target_type, target_id, payload, "
                        + " payload_digest, reason, requested_by, expires_at) "
                        + "VALUES (?, ?, ?, ?, ?, CAST(? AS jsonb), ?, ?, ?, ?) RETURNING id",
                Long.class,
                source, permissionCode, actionType, targetType, targetId, payloadJson,
                payloadDigest, reason, requestedBy, expiresAt);
        if (id == null) {
            throw new IllegalStateException("审批请求创建失败");
        }
        return id;
    }

    public Optional<Map<String, Object>> find(long id) {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT " + COLUMNS + " FROM erp.approval_request WHERE id = ?", id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    public Optional<Map<String, Object>> lock(long id) {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT " + COLUMNS + " FROM erp.approval_request WHERE id = ? FOR UPDATE", id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    public void updateDecision(long id, String status, long decidedBy, String note) {
        jdbc.update("UPDATE erp.approval_request "
                        + "SET status = ?, decided_by = ?, decided_at = now(), decision_note = ? "
                        + "WHERE id = ?",
                status, decidedBy, note, id);
    }

    public void markExpired(long id) {
        jdbc.update("UPDATE erp.approval_request SET status = 'expired' WHERE id = ?", id);
    }

    public void markExecuting(long id) {
        jdbc.update("UPDATE erp.approval_request SET status = 'executing' WHERE id = ?", id);
    }

    public void markExecuted(long id, String resultJson) {
        jdbc.update("UPDATE erp.approval_request "
                        + "SET status = 'executed', executed_at = now(), "
                        + "    execution_result = CAST(? AS jsonb), error = NULL "
                        + "WHERE id = ?",
                resultJson, id);
    }

    public void markFailed(long id, String error) {
        jdbc.update("UPDATE erp.approval_request "
                        + "SET status = 'failed', executed_at = now(), error = ? "
                        + "WHERE id = ?",
                error, id);
    }

    public List<Map<String, Object>> findMine(long userId, String status, int limit) {
        if (status == null || status.isBlank()) {
            return jdbc.queryForList(
                    "SELECT " + COLUMNS + " FROM erp.approval_request WHERE requested_by = ? "
                            + "ORDER BY created_at DESC LIMIT ?",
                    userId, clamp(limit));
        }
        return jdbc.queryForList(
                "SELECT " + COLUMNS + " FROM erp.approval_request "
                        + "WHERE requested_by = ? AND status = ? "
                        + "ORDER BY created_at DESC LIMIT ?",
                userId, status, clamp(limit));
    }

    public List<Map<String, Object>> findAll(String status, Long userId,
                                             int limit, int offset) {
        StringBuilder sql = new StringBuilder(
                "SELECT " + COLUMNS + " FROM erp.approval_request WHERE 1 = 1");
        List<Object> args = new java.util.ArrayList<>();
        if (status != null && !status.isBlank()) {
            sql.append(" AND status = ?");
            args.add(status);
        }
        if (userId != null) {
            sql.append(" AND requested_by = ?");
            args.add(userId);
        }
        sql.append(" ORDER BY created_at DESC LIMIT ? OFFSET ?");
        args.add(clamp(limit));
        args.add(Math.max(offset, 0));
        return jdbc.queryForList(sql.toString(), args.toArray());
    }

    public long countPending() {
        Long count = jdbc.queryForObject(
                "SELECT count(*) FROM erp.approval_request WHERE status = 'pending'",
                Long.class);
        return count == null ? 0 : count;
    }

    private int clamp(int limit) {
        return Math.min(Math.max(limit, 1), 200);
    }
}
