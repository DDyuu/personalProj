package com.erp.agent.audit;

import java.util.UUID;

public record RunContext(UUID runId, Long userId, String mode) {
}
