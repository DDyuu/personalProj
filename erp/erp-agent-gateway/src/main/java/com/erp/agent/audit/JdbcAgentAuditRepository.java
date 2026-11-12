package com.erp.agent.audit;

import org.springframework.jdbc.core.JdbcTemplate;

import java.util.List;
import java.util.Map;
import java.util.UUID;

public class JdbcAgentAuditRepository implements AgentAuditRepository {

    private final JdbcTemplate jdbc;

    public JdbcAgentAuditRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public void insertRun(UUID runId, Long userId, String mode) {
        jdbc.update("""
                INSERT INTO erp.agent_run (run_id, user_id, mode)
                VALUES (?::uuid, ?, ?)
                """, runId.toString(), userId, mode);
    }

    @Override
    public void finishRun(UUID runId, String status) {
        jdbc.update("""
                UPDATE erp.agent_run
                SET status = ?, ended_at = now()
                WHERE run_id = ?::uuid
                """, status, runId.toString());
    }

    @Override
    public void insertToolCall(ToolCallRecord r) {
        jdbc.update("""
                INSERT INTO erp.agent_tool_call
                  (run_id, seq, tool_name, args, result_digest, duration_ms, risk_level, ok)
                VALUES (?::uuid, ?, ?, ?::jsonb, ?, ?, ?, ?)
                """,
                r.context().runId().toString(), r.seq(), r.toolName(), r.argsJson(),
                r.digest(), r.durationMs(), r.risk().name(), r.ok());
    }

    @Override
    public long insertAction(UUID runId, String actionType, String payloadJson) {
        Long id = jdbc.queryForObject("""
                INSERT INTO erp.agent_action (run_id, action_type, payload, status)
                VALUES (?::uuid, ?, ?::jsonb, 'pending')
                RETURNING id
                """, Long.class, runId.toString(), actionType, payloadJson);
        return id == null ? 0L : id;
    }

    @Override
    public Long findPendingActionByIdempotencyKey(String idempotencyKey) {
        List<Long> ids = jdbc.queryForList("""
                SELECT id FROM erp.agent_action
                WHERE action_type = 'create_receipt_draft'
                  AND status = 'pending'
                  AND payload->>'idempotencyKey' = ?
                ORDER BY id DESC
                LIMIT 1
                """, Long.class, idempotencyKey);
        return ids.isEmpty() ? null : ids.get(0);
    }

    @Override
    public List<Map<String, Object>> findRuns(Long userId, int limit) {
        return jdbc.queryForList("""
                SELECT run_id, user_id, mode, intent, status, started_at, ended_at
                FROM erp.agent_run
                WHERE user_id = ?
                ORDER BY started_at DESC
                LIMIT ?
                """, userId, limit);
    }
}
