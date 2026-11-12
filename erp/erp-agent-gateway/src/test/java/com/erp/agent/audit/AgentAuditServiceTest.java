package com.erp.agent.audit;

import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class AgentAuditServiceTest {

    static class CapturingRepository implements AgentAuditRepository {

        final List<ToolCallRecord> records = new ArrayList<>();
        final List<String> finishes = new ArrayList<>();

        @Override
        public void insertRun(UUID runId, Long userId, String mode) {
        }

        @Override
        public void finishRun(UUID runId, String status) {
            finishes.add(status);
        }

        @Override
        public void insertToolCall(ToolCallRecord record) {
            records.add(record);
        }

        @Override
        public long insertAction(UUID runId, String actionType, String payloadJson) {
            return 0L;
        }

        @Override
        public Long findPendingActionByIdempotencyKey(String idempotencyKey) {
            return null;
        }

        @Override
        public List<Map<String, Object>> findRuns(Long userId, int limit) {
            return List.of();
        }
    }

    @Test
    void shouldFinishRunWithAllowedStatus() {
        CapturingRepository repo = new CapturingRepository();
        AgentAuditService service = new AgentAuditService(repo);

        service.finishRun(UUID.randomUUID(), "success");

        assertThat(repo.finishes).containsExactly("success");
    }

    @Test
    void shouldRejectIllegalFinishStatus() {
        AgentAuditService service = new AgentAuditService(new CapturingRepository());

        assertThatThrownBy(() -> service.finishRun(UUID.randomUUID(), "running"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("非法 run 状态");
    }

    @Test
    void shouldRejectWriteToolByRegistryNotByCaller() {
        AgentAuditService service = new AgentAuditService(new CapturingRepository());

        assertThatThrownBy(() -> service.recordToolCall(
                new RunContext(UUID.randomUUID(), 1L, "interactive"),
                1, "post_receipt", Map.of(), 10, true))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("WRITE 必须走待确认动作");
    }

    @Test
    void unknownToolShouldDefaultToRead() {
        AgentAuditService service = new AgentAuditService(new CapturingRepository());

        assertThat(service.resolveRisk("query_semantic")).isEqualTo(RiskLevel.READ);
        assertThat(service.resolveRisk("create_receipt_draft")).isEqualTo(RiskLevel.DRAFT);
        assertThat(service.resolveRisk("post_receipt")).isEqualTo(RiskLevel.WRITE);
    }

    @Test
    void shouldPersistDigestInsteadOfRawResult() {
        CapturingRepository repo = new CapturingRepository();
        AgentAuditService service = new AgentAuditService(repo);

        service.recordToolCall(new RunContext(UUID.randomUUID(), 1L, "interactive"),
                3, "query_semantic", Map.of("view", "v_inventory_batch"), 12, true);

        assertThat(repo.records).hasSize(1);
        ToolCallRecord record = repo.records.get(0);
        assertThat(record.seq()).isEqualTo(3);
        assertThat(record.digest()).matches("[0-9a-f]{64}");
        assertThat(record.risk()).isEqualTo(RiskLevel.READ);
    }

    @Test
    void draftToolShouldBeRecordedAsDraft() {
        CapturingRepository repo = new CapturingRepository();
        AgentAuditService service = new AgentAuditService(repo);

        service.recordToolCall(new RunContext(UUID.randomUUID(), 1L, "interactive"),
                2, "create_receipt_draft", Map.of("po", "PO-1"), 30, true);

        assertThat(repo.records).hasSize(1);
        assertThat(repo.records.get(0).risk()).isEqualTo(RiskLevel.DRAFT);
    }

    @Test
    void digestShouldBeStableAndHexOnly() {
        AgentAuditService service = new AgentAuditService(new CapturingRepository());

        String first = service.digest("a".repeat(10_000));
        String second = service.digest("a".repeat(10_000));

        assertThat(first).matches("[0-9a-f]{64}");
        assertThat(first).isEqualTo(second);
    }

    @Test
    void riskLevelShouldHaveThreeValues() {
        assertThat(RiskLevel.values()).containsExactly(
                RiskLevel.READ, RiskLevel.DRAFT, RiskLevel.WRITE);
    }
}
