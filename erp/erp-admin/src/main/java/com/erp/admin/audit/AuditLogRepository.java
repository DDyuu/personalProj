package com.erp.admin.audit;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@Repository
public class AuditLogRepository {

    private final JdbcTemplate jdbc;

    public AuditLogRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public void insertOperation(long userId,
                                String source,
                                String permissionCode,
                                String operation,
                                String targetType,
                                String targetId,
                                String paramsJson,
                                String resultStatus,
                                String error,
                                Long approvalId) {
        jdbc.update(
                "INSERT INTO erp.biz_operation_log "
                        + "(user_id, source, permission_code, operation, target_type, target_id, "
                        + " params, result_status, error, approval_id) "
                        + "VALUES (?, ?, ?, ?, ?, ?, CAST(? AS jsonb), ?, ?, ?)",
                userId, source, permissionCode, operation, targetType, targetId,
                paramsJson, resultStatus, error, approvalId);
    }

    public List<Map<String, Object>> findOperations(Long userId,
                                                    String permissionCode,
                                                    String resultStatus,
                                                    int limit) {
        StringBuilder sql = new StringBuilder(
                "SELECT id, user_id, source, permission_code, operation, target_type, target_id, "
                        + "params::text AS params, result_status, error, approval_id, created_at "
                        + "FROM erp.biz_operation_log WHERE 1 = 1");
        List<Object> args = new ArrayList<>();
        if (userId != null) {
            sql.append(" AND user_id = ?");
            args.add(userId);
        }
        if (permissionCode != null && !permissionCode.isBlank()) {
            sql.append(" AND permission_code = ?");
            args.add(permissionCode);
        }
        if (resultStatus != null && !resultStatus.isBlank()) {
            sql.append(" AND result_status = ?");
            args.add(resultStatus);
        }
        sql.append(" ORDER BY created_at DESC LIMIT ?");
        args.add(Math.min(Math.max(limit, 1), 500));
        return jdbc.queryForList(sql.toString(), args.toArray());
    }

    public List<Map<String, Object>> findToolCalls(Long userId,
                                                   String riskLevel,
                                                   String toolName,
                                                   Boolean ok,
                                                   int limit) {
        StringBuilder sql = new StringBuilder(
                "SELECT tc.id, tc.run_id, r.user_id, r.mode, r.status AS run_status, "
                        + "tc.seq, tc.tool_name, tc.args::text AS args, tc.result_digest, "
                        + "tc.row_count, tc.duration_ms, tc.risk_level, tc.ok, tc.error, tc.created_at "
                        + "FROM erp.agent_tool_call tc "
                        + "JOIN erp.agent_run r ON r.run_id = tc.run_id WHERE 1 = 1");
        List<Object> args = new ArrayList<>();
        if (userId != null) {
            sql.append(" AND r.user_id = ?");
            args.add(userId);
        }
        if (riskLevel != null && !riskLevel.isBlank()) {
            sql.append(" AND tc.risk_level = ?");
            args.add(riskLevel);
        }
        if (toolName != null && !toolName.isBlank()) {
            sql.append(" AND tc.tool_name LIKE ?");
            args.add("%" + toolName + "%");
        }
        if (ok != null) {
            sql.append(" AND tc.ok = ?");
            args.add(ok);
        }
        sql.append(" ORDER BY tc.created_at DESC LIMIT ?");
        args.add(Math.min(Math.max(limit, 1), 500));
        return jdbc.queryForList(sql.toString(), args.toArray());
    }
}
