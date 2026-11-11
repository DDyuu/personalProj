package com.erp.agent.entry;

import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class DocEntryServiceTest {

    private static final String PAYLOAD = """
            {"draft":{"poNo":"PO-2026-0001","receiptDate":"2026-11-11","warehouseId":1,
              "lines":[{"poLineId":11,"materialId":101,"qty":10,"unitPrice":1.20,"batchNo":"B1"}]}}
            """;

    private static final String FLAT_PAYLOAD = """
            {"poNo":"PO-2026-0001","receiptDate":"2026-11-11",
              "lines":[{"poLineId":11,"materialId":101,"qty":10,"batchNo":"B1"}]}
            """;

    @Test
    void approve_creates_draft_grn_and_marks_action() {
        FakeRepo repo = new FakeRepo();
        repo.action = new DocEntryRepository.ActionRow(7, UUID.randomUUID(),
                "create_receipt_draft", "pending", PAYLOAD);
        repo.po = new DocEntryRepository.PoHead(1, "PO-2026-0001", "APPROVED");
        repo.line = new DocEntryRepository.PoLineRow(11, 101,
                new BigDecimal("100"), new BigDecimal("20"), new BigDecimal("1.20"));
        repo.warehouse = new DocEntryRepository.WarehouseRow(1, "WH01", "主仓");

        Map<String, Object> result = new DocEntryService(repo).approve(
                7, new DocEntryService.ApproveRequest(null, null, null),
                9L, List.of(2L), false);

        assertThat(result.get("grnNo")).isEqualTo("GRN-20261111-7");
        assertThat(repo.insertedLines).hasSize(1);
        assertThat(repo.insertedLines.get(0).batchNo()).isEqualTo("B1");
        assertThat(repo.markedStatus).isEqualTo("approved");
    }

    @Test
    void approve_supports_flat_payload_from_m2() {
        FakeRepo repo = baseRepo();
        repo.action = new DocEntryRepository.ActionRow(7, UUID.randomUUID(),
                "create_receipt_draft", "pending", FLAT_PAYLOAD);

        Map<String, Object> result = new DocEntryService(repo).approve(
                7, new DocEntryService.ApproveRequest(null, null, null),
                9L, List.of(2L), false);

        assertThat(result.get("grnNo")).isEqualTo("GRN-20261111-7");
        assertThat(repo.insertedLines).hasSize(1);
        assertThat(repo.markedStatus).isEqualTo("approved");
        assertThat(repo.markedPayload).contains("\"draft\"");
    }

    @Test
    void approve_rejects_qty_over_remaining() {
        FakeRepo repo = baseRepo();
        repo.action = new DocEntryRepository.ActionRow(7, UUID.randomUUID(),
                "create_receipt_draft", "pending",
                PAYLOAD.replace("\"qty\":10", "\"qty\":81"));

        assertThatThrownBy(() -> new DocEntryService(repo).approve(
                7, new DocEntryService.ApproveRequest(null, null, null),
                9L, List.of(2L), false))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("超过 PO 剩余量");
        assertThat(repo.markedStatus).isNull();
    }

    @Test
    void approve_is_rejected_when_action_already_handled() {
        FakeRepo repo = baseRepo();
        repo.action = new DocEntryRepository.ActionRow(7, UUID.randomUUID(),
                "create_receipt_draft", "approved", PAYLOAD);

        assertThatThrownBy(() -> new DocEntryService(repo).approve(
                7, new DocEntryService.ApproveRequest(null, null, null),
                9L, List.of(2L), false))
                .isInstanceOf(IllegalStateException.class);
    }

    @Test
    void approve_generates_batch_no_when_missing() {
        FakeRepo repo = baseRepo();
        repo.action = new DocEntryRepository.ActionRow(7, UUID.randomUUID(),
                "create_receipt_draft", "pending", PAYLOAD.replace("\"batchNo\":\"B1\"", "\"batchNo\":null"));

        new DocEntryService(repo).approve(
                7, new DocEntryService.ApproveRequest(null, null, null),
                9L, List.of(2L), false);

        assertThat(repo.insertedLines.get(0).batchNo()).startsWith("AUTO-20261111-7-");
    }

    @Test
    void reject_marks_rejected_with_reason() {
        FakeRepo repo = baseRepo();
        repo.action = new DocEntryRepository.ActionRow(7, UUID.randomUUID(),
                "create_receipt_draft", "pending", PAYLOAD);

        Map<String, Object> result = new DocEntryService(repo).reject(7, "单价需复核", 9L);

        assertThat(result.get("status")).isEqualTo("rejected");
        assertThat(repo.markedPayload).contains("单价需复核");
    }

    private FakeRepo baseRepo() {
        FakeRepo repo = new FakeRepo();
        repo.po = new DocEntryRepository.PoHead(1, "PO-2026-0001", "APPROVED");
        repo.line = new DocEntryRepository.PoLineRow(11, 101,
                new BigDecimal("100"), new BigDecimal("20"), new BigDecimal("1.20"));
        repo.warehouse = new DocEntryRepository.WarehouseRow(1, "WH01", "主仓");
        return repo;
    }

    record InsertedLine(long poLineId, long materialId, BigDecimal qty,
                        String batchNo, BigDecimal unitPrice) {
    }

    static class FakeRepo implements DocEntryRepository {
        ActionRow action;
        PoHead po;
        PoLineRow line;
        WarehouseRow warehouse;
        String markedStatus;
        String markedPayload;
        final List<InsertedLine> insertedLines = new ArrayList<>();

        public List<Map<String, Object>> listActions(String status, int limit) { return List.of(); }
        public Optional<Map<String, Object>> findAction(long id) { return Optional.empty(); }
        public Optional<ActionRow> lockAction(long id) { return Optional.ofNullable(action); }
        public Optional<PoHead> findApprovedPo(String poNo, List<Long> deptIds) { return Optional.ofNullable(po); }
        public Optional<PoLineRow> lockPoLine(long poLineId, long poId) { return Optional.ofNullable(line); }
        public Optional<PoLineRow> findPoLineByMaterial(long poId, Long materialId, String code) {
            return Optional.ofNullable(line);
        }
        public Optional<WarehouseRow> findWarehouse(long warehouseId) { return Optional.ofNullable(warehouse); }
        public Optional<WarehouseRow> defaultWarehouse() { return Optional.ofNullable(warehouse); }
        public boolean existsGrn(String grnNo) { return false; }
        public long insertGrn(String grnNo, long poId, LocalDate d, long w, long u) { return 100L; }
        public void insertGrnLine(long grnId, long poLineId, long materialId,
                                  BigDecimal qty, String batchNo, BigDecimal unitPrice) {
            insertedLines.add(new InsertedLine(poLineId, materialId, qty, batchNo, unitPrice));
        }
        public void markApproved(long actionId, long userId, String payloadJson) {
            markedStatus = "approved";
            markedPayload = payloadJson;
        }
        public void markRejected(long actionId, long userId, String payloadJson) {
            markedStatus = "rejected";
            markedPayload = payloadJson;
        }
    }
}
