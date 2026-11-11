package com.erp.agent.entry;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

/**
 * HITL 动作与 GRN 草稿的持久化边界。
 * 服务层只依赖本接口，测试用内存实现，不 mock JdbcTemplate 的 SQL 字符串。
 */
public interface DocEntryRepository {

    record ActionRow(long id, UUID runId, String actionType, String status, String payload) {
    }

    record PoHead(long id, String poNo, String status) {
    }

    record PoLineRow(long id, long materialId, BigDecimal qty,
                     BigDecimal receivedQty, BigDecimal unitPrice) {
    }

    record WarehouseRow(long id, String code, String name) {
    }

    List<Map<String, Object>> listActions(String status, int limit);

    Optional<Map<String, Object>> findAction(long id);

    Optional<ActionRow> lockAction(long id);

    Optional<PoHead> findApprovedPo(String poNo, List<Long> deptIds);

    Optional<PoLineRow> lockPoLine(long poLineId, long poId);

    Optional<PoLineRow> findPoLineByMaterial(long poId, Long materialId, String materialCode);

    Optional<WarehouseRow> findWarehouse(long warehouseId);

    Optional<WarehouseRow> defaultWarehouse();

    boolean existsGrn(String grnNo);

    long insertGrn(String grnNo, long poId, LocalDate receiptDate,
                   long warehouseId, long userId);

    void insertGrnLine(long grnId, long poLineId, long materialId,
                       BigDecimal qty, String batchNo, BigDecimal unitPrice);

    void markApproved(long actionId, long userId, String payloadJson);

    void markRejected(long actionId, long userId, String payloadJson);
}
