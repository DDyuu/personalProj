package com.erp.agent.audit;

import java.util.List;
import java.util.Map;
import java.util.UUID;

public interface AgentAuditRepository {

    void insertRun(UUID runId, Long userId, String mode);

    void finishRun(UUID runId, String status);

    void insertToolCall(ToolCallRecord record);

    long insertAction(UUID runId, String actionType, String payloadJson);

    Long findPendingActionByIdempotencyKey(String idempotencyKey);

    List<Map<String, Object>> findRuns(Long userId, int limit);
}
