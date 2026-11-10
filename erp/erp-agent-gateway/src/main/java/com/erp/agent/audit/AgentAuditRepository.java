package com.erp.agent.audit;

import java.util.UUID;

public interface AgentAuditRepository {

    void insertRun(UUID runId, Long userId, String mode);

    void insertToolCall(ToolCallRecord record);
}
